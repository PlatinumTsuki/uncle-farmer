"""A pretend Mist World for long runs: a small server that speaks the agent's protocol.

The bot connects to it exactly as to a real game - AgentLink finds its port file, authenticates,
sends one line and reads one line back (link.py, StateServer.java) - so the whole run is real:
the scan, the setup, the script, the fights, the end. Behind the protocol is a small world:

  - one character on a real map (atlas), walking with the keys the bot holds, against the map's
    walls (MapModel.ok), at a walking speed;
  - monsters that spawn in the map's own monster zones, wander, fight back when we are close,
    die, and drop loot into the bag;
  - our skills on the attack keys, with their cooldowns and the global cooldown, reported as the
    agent reports them (`casts`: who cast what, whom it hit, which monsters died);
  - HP and MP, potions on hotkeys, the character sheet (`ask sheet`) with contribution, experience,
    bag load, drop time and fusion power;
  - on a map with a danger zone, once a test asks for it (danger()): 45 % pulses on a character in
    the zone that nothing protects, fusion beasts on the bag's beast panel, and their fusion power;
  - once a test asks for them: doors to the next map (use_doors), a map poisoned all over (poison),
    the hearthstone and the city a death goes back to, monsters that block the tile they stand
    on (solid), as the game's do.

Time is the run's own clock (SimClock): waiting moves it on at once, so a night's farming runs in
minutes. Every request also moves it on a little, as a real round trip does, so a loop that only
polls the clock still gets somewhere.

`truth` counts what really happened (kills we made, loot, contribution, deaths), to hold the
bot's results against. `faults` injects trouble: drop the connection, delay a reply, garble a
line, kill the character, fill the bag. `events` are the game's occasional surprises, grown from
problems seen in real runs (see test_soak.py)."""

from __future__ import annotations

import json
import math
import os
import random
import secrets
import socket
import threading
from typing import Any

from unclefarmer import applog, atlas, dangerzones, gamekeys, paths, settings
from unclefarmer.engine import beasts

ME = 4242
NAME = "Simchar"
MAX_PLAYER_LEVEL = 100
SPEED = 4.0             # tiles a second, walking
ROUND_TRIP = 0.0003     # seconds of game time one request takes
SHEET_DELAY = 0.3       # the server answers the sheet request this much later
GCD = 1.2
SKILLS = [               # (name, cooldown s, damage, reach in tiles)
    ("Heavy Strike", 0.0, 2600, 2.5),
    ("Rending Blow", 6.0, 5200, 2.5),
    ("Crushing Leap", 12.0, 8800, 6.0),
    ("Whirling Cut", 9.0, 4100, 3.0),
]
ATTACK_KEYS = gamekeys.attack_key_list()   # the game's attack keys without an input.ini: what the scan reads
PK_KEY, TARGET_KEY = settings.PROFILE_DEFAULTS["pk_key"], settings.PROFILE_DEFAULTS["target_mode_key"]
MOVE = {"w": (0, -1), "s": (0, 1), "a": (-1, 0), "d": (1, 0)}
def tile(v: float) -> int:
    """The tile a position is on: the nearest whole number, as the game rounds (the agent's sight
    check takes (raw + 500) / 1000). Not int(): at x 85.8 the character stands on tile 86."""
    return int(math.floor(v + 0.5))


LOOT = ["Level 1 Garnet Shard", "Level 1 Opal Shard", "Wolf Fur", "Arnebia"]
HOTKEYS = {"1": "Large Red Potion", "2": "Large Blue Potion"}     # on the hotkey bar from the start
# A class's own skill set, for the class simulations: (name, cooldown, damage or heal, reach, kind).
# The names are the game's own (data/skills.json), so the skill book takes the right class.
CLASS_SKILLS = {
    "Warrior": [(n, cd, dmg, reach, "attack") for n, cd, dmg, reach in SKILLS],
    "Priest": [("Retribution", 0.0, 2600, 20.0, "attack"), ("Heal", 0.0, 9000, 20.0, "heal")],
    "Witcher": [("Shadow Arrow", 0.0, 2600, 20.0, "attack"), ("Healing Wave", 0.0, 9000, 20.0, "heal")],
}
PET = 10001                  # the pet's id, out in the world and in the pet list
PET_NAME = "Wild Eagle>><< Sky"
PET_RED = "Pet Large Red Potion"
RICE = "Pet Rice Roll"
RESPAWN_ROWS = ["Please select your respawn method", "Map Respawn", "Respawn back to the City"]
PULSE_SHARE = 0.45          # a danger zone's pulse: this share of max HP
BEAST_GAP = 6.2             # seconds the server wants between two fusion changes
FUSION_USED = 3.0           # fusion power a minute with a beast on...
FUSION_BACK = 6.0           # ...and back a minute with none
FUSION_LEAST = 10.0         # under it the game puts no beast on
BEAST_PANEL = 2             # the bag panel of the fusion beasts


class SimClock:
    """The run's clock: game time that only moves when someone waits (or asks the game)."""

    def __init__(self, start: float):
        self._now = start
        self._lock = threading.Lock()

    def time(self) -> float:
        with self._lock:
            return self._now

    def advance(self, seconds: float) -> None:
        if seconds > 0:
            with self._lock:
                self._now += seconds

    def sleep(self, seconds: float) -> None:
        self.advance(seconds)

    def wait(self, event: Any, timeout: float | None = None) -> bool:
        if event.is_set():
            return True
        self.advance(timeout or 0.0)
        return bool(event.is_set())


class Monster:
    def __init__(self, mid: int, x: float, y: float, zone: tuple[float, float, float, float], level: int):
        self.id = mid
        self.x, self.y = x, y
        self.zone = zone
        self.maxhp = self.hp = 30000 + 400 * level
        self.name = "Sim Wolf"
        self.hit_at = 0.0          # when it last hit us
        self.died_at: float | None = None
        self.hit_by_us = False
        self.critter = False       # takes no damage and never attacks (a town's ducks and hens)
        self.on_pet = False        # goes for our pet, not for us


class World:
    """The game state behind the protocol. Every method runs under the server's lock."""

    def __init__(self, map_id: int, clock: SimClock, seed: int = 7, monsters: int = 12, *, level: int = 60):
        if not 1 <= level <= MAX_PLAYER_LEVEL:
            raise ValueError(f"Player level must be between 1 and {MAX_PLAYER_LEVEL}: {level}")
        self.clock = clock
        self.rnd = random.Random(seed)
        self.map_id = map_id
        self.model = atlas.model(map_id)
        self.zones = [tuple(z["rect"]) for z in atlas.zones(map_id, ("monster",))] or [
            (1, 1, self.model.w, self.model.h)]
        self.x, self.y = self._start_cell()
        self.maxhp, self.maxmp = 60000, 40000
        self.hp, self.mp = self.maxhp, self.maxmp
        self.level = level
        self.contribution = 100000
        self.xp_needed = -1 if level == MAX_PLAYER_LEVEL else 900000
        self.drop_seconds = 7 * 3600
        self.load, self.maxload = 1200, 4000
        self.bag: dict[str, int] = {"Large Red Potion": 400, "Large Blue Potion": 400, "Arnebia": 5000}
        self.types: dict[str, int] = {}          # item name -> its type id (hotkeys point at types)
        self.held: dict[int, set[str]] = {}      # connection -> keys it holds
        self.target: int | None = None
        self.monsters: dict[int, Monster] = {}
        self.want_monsters = monsters
        self._next_id = -100
        self.casts: list[dict[str, Any]] = []
        self.deaths: list[list[int]] = []
        self.seq = 0
        self.cooldown: dict[str, float] = {}
        self.gcd_end = 0.0
        self.last = clock.time()
        self.sheet_seen: float | None = None
        self.sheet: dict[str, Any] | None = None     # the last sheet that arrived, as it was then
        self.sheet_due: float | None = None          # an asked-for sheet on its way
        self.vitals_seen: float | None = None
        self.dead = False
        self.dialog: dict[str, Any] | None = None     # an open window: {"kind", "rows"}
        self.pk_mode = 0
        self.target_mode = 0        # "all": the bot sets it to "enemies" with the v key
        self.follow: int | None = None    # the follow attack: walking after this target
        self.truth = {"kills": 0, "loot": 0, "contribution": 0, "deaths": 0, "potions": 0, "casts": 0}
        self.events = Events()
        self.chat_open = False      # the game's chat line has the keys (input mode 5)
        self.busy_until = 0.0
        self.frozen = False
        self.hotkeys = dict(HOTKEYS)     # hotkey -> item on the bar
        self.skills: list[tuple[Any, ...]] = [tuple(s) + ("attack",) if len(s) == 4 else tuple(s) for s in SKILLS]
        self.pet: dict[str, Any] | None = None     # our pet out in the world (with_pet)
        self.points_seen: float | None = None      # when the points key (T) was last answered
        self.pet_vitals_seen: float | None = None
        self.target_reports = False      # casts name whom they struck ("targets", agent 44)
        self.walls_block_select = False  # select refuses without a clear line (agent 41's sight check)
        self.pet_hunters = 0             # monsters about that go for the pet, kept up as they die
        self.beasts: list[dict[str, Any]] = []   # our fusion beasts (add_beast), the panel's rows
        self.fusion = 100.0                      # fusion power
        self.fused_at = clock.time()             # ... as of when
        self.beast_changed = -math.inf
        self.panel, self.cursor = 0, 0           # the bag panel and its cursor (used once we own a beast)
        self.talents: list[str] = []             # activated talents (mem skills)
        self.zone: dangerzones.Zone | None = None     # the danger zone that hurts here (danger())
        self.pulse_every = 0.0
        self.next_pulse = 0.0
        self.home: tuple[float, float] | None = None
        self.chests: dict[int, tuple[float, float]] = {}    # treasure chests standing (add_chest)
        self.bare_since: float | None = None     # in the zone with nothing protecting us since
        self.poisoned: set[int] = set()          # maps whose whole ground pulses (poison())
        self.doors = False                       # walking onto an exit goes to the next map (use_doors)
        self.solid = False                       # a live monster blocks the tile it stands on
        self.select_reach = 14.0                 # tiles the target keys reach (20 live)
        self.cast_pause = 0.0                    # seconds the client holds us still after each cast (0.45 live)
        self.paused = (0.0, 0.0)                 # ... the pause of the last cast: from, to
        self.free_walk: set[int] | None = None   # connections that had it end (agent 91 freewalk); None: an agent without
        self.strict = False                      # the server puts back a step made in that pause
        self.walked = {"casts": 0, "moving": 0, "stood": 0, "stood_ms": 0, "ended": 0, "put": 0, "back": 0}
        self.loading = False                     # just arrived: walking waits for the keys to be let go
        self.city: tuple[int, float, float] | None = None   # the hearthstone, and a death's "city"
        self.crowds: dict[int, int] = {}         # monsters kept on a map reached through a door...
        self.spawn_in: dict[int, tuple[float, float, float, float]] = {}    # ... and where
        for _i in range(monsters):
            self._spawn()

    def with_pet(self, hp: int = 120000, amiability: float = 80.0, hunters: int = 0) -> None:
        """Our pet out beside us, its potions and food in the bag; `hunters` monsters go for the
        pet rather than for us (they spawn near it)."""
        self.pet = {"hp": float(hp), "maxhp": hp, "mp": 50000, "maxmp": 50000, "amiability": amiability,
                    "x": self.x + 1.5, "y": self.y, "dead": False}
        self.bag[PET_RED] = 300
        self.bag[RICE] = 50
        self.hotkeys["3"] = PET_RED
        self.target_reports = True
        self.pet_hunters = hunters
        for _i in range(hunters):
            self._spawn(near=True, on_pet=True)

    def use_class(self, cls: str) -> None:
        self.skills = list(CLASS_SKILLS[cls])

    # ------------------------------------------------------------------ a danger zone
    def danger(self, pulse: float = 18.0) -> None:
        """The map's danger zone, as in the game: walkable, and every `pulse` seconds it takes
        PULSE_SHARE of max HP from a character in it that nothing protects (any fusion beast; the
        swamp: Poison Immunity too). A respawn comes back where we stand now."""
        self.zone = dangerzones.for_map(self.map_id)[0]
        self.model = atlas.open_model(self.map_id, frozenset({self.zone.kind}))
        self.home = (self.x, self.y)
        self._pulsing(pulse)

    def _pulsing(self, pulse: float) -> None:
        self.pulse_every, self.next_pulse = pulse, self.clock.time() + pulse
        self.truth.update(zone_hits=0, bare_longest=0, beast_ran_out=0, beasts_on=0)
        self.truth["fusion_low"] = int(self.fusion)

    # ------------------------------------------------------------------ doors, a poisoned map
    def poison(self, mid: int, pulse: float = 18.0) -> None:
        """A map whose whole ground pulses like a danger zone (Polson Wetland): any fusion beast
        protects, or Poison Immunity."""
        self.poisoned.add(mid)
        self._pulsing(pulse)

    def use_doors(self, city: tuple[int, float, float] | None = None) -> None:
        """Walking onto a map's exit goes to the next map (atlas arrivals), as in the game; city:
        where the hearthstone and a death's city respawn take us."""
        self.doors, self.city = True, city
        if city is not None:
            self.bag["Hearthstone"] = 1

    def go_to(self, dest: int, cell: tuple[float, float]) -> None:
        zone = self.zone if self.zone is not None and self.zone.map == dest else None     # walkable, as in the game
        self.map_id = dest
        self.model = atlas.model(dest) if zone is None else atlas.open_model(dest, frozenset({zone.kind}))
        self.x, self.y = float(cell[0]), float(cell[1])
        self.monsters.clear()
        self.target = self.follow = None
        self.loading = True
        self.zones = [tuple(z["rect"]) for z in atlas.zones(dest, ("monster",))] or [(1, 1, self.model.w,
                                                                                      self.model.h)]
        if dest in self.spawn_in:
            self.zones = [self.spawn_in[dest]]
        self.want_monsters = self.crowds.get(dest, 0)
        for _i in range(self.want_monsters):
            self._spawn()

    def _through_door(self) -> None:
        at = (tile(self.x), tile(self.y))
        for e in atlas.maps()[self.map_id].get("exits", []):
            x0, y0, x1, y1 = e["rect"]
            if e.get("dest") and x0 <= at[0] <= x1 and y0 <= at[1] <= y1:
                came = self.map_id
                point = next(a["point"] for a in atlas.maps()[e["dest"]]["arrivals"]
                             if came in a["sources"] and a.get("point"))
                self.go_to(int(e["dest"]), (point[0], point[1]))
                return

    def add_chest(self, x: float, y: float, cid: int = -900) -> None:
        """A treasure chest at (x, y), seen as the agent sees one (a monster named Chest with a town
        NPC's HP): selected, Enter from 4 steps opens its menu, "Open the chest" takes it."""
        self.chests[cid] = (float(x), float(y))

    def add_beast(self, name: str, beast_id: int = 501) -> None:
        """One of our fusion beasts (its kind and HP from data/beasts.json), off."""
        self.beasts.append({"id": beast_id, "name": name, "active": False, "usable_at": 0, "expires_at": 0})

    def in_zone(self) -> bool:
        if self.map_id in self.poisoned:
            return True
        closed = atlas.model(self.map_id)
        return self.zone is not None and closed.in_zone(self.x, self.y) is not None

    def protected(self) -> bool:
        if any(b["active"] for b in self.beasts):
            return True
        if self.map_id in self.poisoned:
            return "Poison Immunity" in self.talents
        return self.zone is not None and self.zone.talent is not None and self.zone.talent in self.talents

    def _fusion(self, now: float) -> None:
        elapsed, self.fused_at = now - self.fused_at, now
        on = next((b for b in self.beasts if b["active"]), None)
        if on is None:
            self.fusion = min(100.0, self.fusion + FUSION_BACK * elapsed / 60.0)
            return
        self.fusion = max(0.0, self.fusion - FUSION_USED * elapsed / 60.0)
        if "fusion_low" in self.truth:
            self.truth["fusion_low"] = min(self.truth["fusion_low"], int(self.fusion))
        if self.fusion <= 0:
            self.unfuse(on)
            self.truth["beast_ran_out"] = self.truth.get("beast_ran_out", 0) + 1

    def _pulses(self, now: float) -> None:
        if not self.pulse_every or self.dead:
            return
        bare = self.in_zone() and not self.protected()
        self.bare_since = (self.bare_since or now) if bare else None
        if self.bare_since is not None:             # the longest stretch in the zone unprotected (s)
            self.truth["bare_longest"] = max(self.truth["bare_longest"], int(now - self.bare_since))
        while now >= self.next_pulse:
            self.next_pulse += self.pulse_every
            if bare and not self.dead:
                self.truth["zone_hits"] += 1
                self._hurt(PULSE_SHARE * self.maxhp)

    def _beast_hp(self, beast: dict[str, Any]) -> int:
        return int(beasts.known().get(beast["name"], {}).get("hp", 0))

    def fuse(self, beast: dict[str, Any]) -> None:
        """On: max HP up by the beast's, HP as it was (as the game does it)."""
        beast["active"] = True
        self.maxhp += self._beast_hp(beast)
        self.truth["beasts_on"] = self.truth.get("beasts_on", 0) + 1

    def unfuse(self, beast: dict[str, Any]) -> None:
        """Off: max HP down again, and HP capped to it."""
        beast["active"] = False
        self.maxhp -= self._beast_hp(beast)
        self.hp = min(self.hp, self.maxhp)

    def _panel_key(self, key: str) -> None:
        if key in ("left", "right"):
            self.panel = (self.panel + (1 if key == "right" else -1)) % 7
            self.cursor = 0
        elif key in ("up", "down"):
            rows = len(self.beasts) if self.panel == BEAST_PANEL else 1
            self.cursor = (self.cursor + (1 if key == "down" else -1)) % rows
        elif self.panel == BEAST_PANEL and self.cursor < len(self.beasts):
            self._use_beast(self.beasts[self.cursor])

    def _use_beast(self, beast: dict[str, Any]) -> None:
        now = self.clock.time()
        if now - self.beast_changed < BEAST_GAP:
            return                    # the server ignores a change this soon
        if beast["active"]:
            self.unfuse(beast)
        elif self.fusion < FUSION_LEAST:
            return
        else:
            for other in self.beasts:
                if other["active"]:
                    self.unfuse(other)
            self.fuse(beast)
        self.beast_changed = now

    # ------------------------------------------------------------------ the world moving on
    def _start_cell(self) -> tuple[float, float]:
        z = self.zones[0]
        cx, cy = int((z[0] + z[2]) / 2), int((z[1] + z[3]) / 2)
        c = self.model.nearest_walkable(cx, cy, 60) or self.model.nearest_walkable(self.model.w // 2,
                                                                                    self.model.h // 2, 400)
        if c is None:
            raise RuntimeError("the pretend game's map has no walkable cell")
        return float(c[0]), float(c[1])

    def _spawn(self, near: bool = False, critter: bool = False, on_pet: bool = False) -> None:
        for _try in range(40):
            z = self.rnd.choice(self.zones)
            if near:
                x, y = self.x + self.rnd.uniform(-5, 5), self.y + self.rnd.uniform(-5, 5)
            else:
                x, y = self.rnd.uniform(z[0], z[2]), self.rnd.uniform(z[1], z[3])
            if self.model.ok(tile(x), tile(y)):
                mid = self._free_id()
                m = Monster(mid, x, y, z, self.rnd.randint(50, 62))
                if critter:
                    m.name, m.critter = "Sim Duck", True
                m.on_pet = on_pet
                self.monsters[mid] = m
                return

    def _free_id(self) -> int:
        """A monster id the way the game hands them out: from a small pool, reused once its last
        holder is gone (a respawned monster comes back under an old id), new only when every one
        is taken. So whatever the bot keeps per monster id stays as small as in a real night."""
        for mid in range(-101, self._next_id - 1, -1):
            if mid not in self.monsters:
                return mid
        self._next_id -= 1
        return self._next_id

    def ask_sheet(self) -> None:
        """The server answers `ask sheet` about 0.3 s later, with the sheet as it is then."""
        if self.sheet_due is None:
            self.sheet_due = self.clock.time() + SHEET_DELAY

    def _sheet_arrives(self, now: float) -> None:
        if self.sheet_due is None or now < self.sheet_due:
            return
        self.sheet_due = None
        self.sheet_seen = now
        self.sheet = {"level": self.level, "mp": int(self.mp), "maxmp": self.maxmp, "hp": int(self.hp),
                      "maxhp": self.maxhp, "load": self.load, "maxload": self.maxload,
                      "fusion": round(self.fusion, 1) if self.beasts else 99.0,
                      "drop_seconds": int(self.drop_seconds), "counter": 0, "counter_name": "",
                      "contribution": self.contribution, "xp_needed": self.xp_needed, "merit": 0}

    def update(self) -> None:
        now = self.clock.time()
        if self.beasts:
            self._fusion(now)
        self._sheet_arrives(now)
        dt = min(5.0, now - self.last)
        self.last = now
        if dt <= 0:
            return
        self._walk(dt)
        self._pet_moves(dt)
        self._pulses(now)
        for m in list(self.monsters.values()):
            if m.died_at is not None:
                if now - m.died_at > 3.0:
                    del self.monsters[m.id]
                continue
            self._monster(m, now, dt)
        self._events(now, dt)
        alive = sum(1 for m in self.monsters.values() if m.died_at is None and not m.critter)
        if alive < self.want_monsters and self.rnd.random() < dt / 4.0:
            self._spawn()
        hunting = sum(1 for m in self.monsters.values() if m.died_at is None and m.on_pet)
        if self.pet is not None and hunting < self.pet_hunters and self.rnd.random() < dt / 8.0:
            self._spawn(near=True, on_pet=True)
        self.drop_seconds = max(0.0, self.drop_seconds - dt)
        if not self.dead:
            self.hp = min(self.maxhp, self.hp + 120 * dt)
            self.mp = min(self.maxmp, self.mp + 60 * dt)

    def _events(self, now: float, dt: float) -> None:
        ev = self.events
        for name in ("critter", "popup", "chatbox", "busy", "freeze", "pack"):
            chance = getattr(ev, name)
            if not chance or self.rnd.random() >= chance * dt / 60.0:
                continue
            if name == "chatbox" and self.chat_open:
                continue        # already open: one close answers it, so it isn't counted again
            ev.happened[name] = ev.happened.get(name, 0) + 1
            if name == "critter":
                self._spawn(near=True, critter=True)
            elif name == "popup" and self.dialog is None and not self.dead:
                self.open_window("popup", ["Sim Friend invites you to join the team Sim Team", "Accept", "Decline"])
            elif name == "chatbox":
                self.chat_open = True
            elif name == "busy":
                self.busy_until = now + self.rnd.uniform(0.5, 3.0)
            elif name == "freeze":
                self.frozen = True
            elif name == "pack":
                for _i in range(4):
                    self._spawn(near=True)

    def _walk(self, dt: float) -> None:
        if self.dead:
            return
        keys: set[str] = (set[str]().union(*self.held.values()) if self.held and self.dialog is None
                          and not self.chat_open else set())
        dx = sum(MOVE[k][0] for k in keys if k in MOVE)
        dy = sum(MOVE[k][1] for k in keys if k in MOVE)
        if self.loading:
            self.loading = bool(dx or dy)     # (the new map: nothing moves until the keys are let go)
            return
        if dx or dy:
            self.follow = None        # walking keys take over from the follow attack
        elif self.follow is not None:
            self._follow(dt)
            return
        if not dx and not dy:
            return
        now = self.clock.time()
        held = max(0.0, min(now, self.paused[1]) - max(now - dt, self.paused[0]))     # of dt, in the pause
        if held and self.free_walk:
            if self.strict:
                self.walked["put"] += 1
                self.walked["back"] += 1
                self.paused = (0.0, 0.0)
                if self.walked["back"] >= 5:      # (FreeWalk.BACK_MOST)
                    self.free_walk.clear()
                return
        elif held:
            dt -= held
        step = SPEED * dt
        nx, ny = self.x + dx * step, self.y + dy * step
        if self.model.ok(tile(nx), tile(self.y)) and not self._taken(tile(nx), tile(self.y)):
            self.x = nx
        if self.model.ok(tile(self.x), tile(ny)) and not self._taken(tile(self.x), tile(ny)):
            self.y = ny
        if self.doors:
            self._through_door()

    def _taken(self, x: int, y: int) -> bool:
        """A live monster stands on this tile, not ours (solid): no step onto it."""
        return (self.solid and (x, y) != (tile(self.x), tile(self.y))
                and any(m.died_at is None and not m.critter and (tile(m.x), tile(m.y)) == (x, y)
                        for m in self.monsters.values()))

    def _pet_moves(self, dt: float) -> None:
        """The pet keeps beside us, and its amiability slowly falls (food puts it back)."""
        pet = self.pet
        if pet is None or pet["dead"]:
            return
        pet["x"], pet["y"] = self.x + 1.5, self.y
        pet["amiability"] = max(0.0, pet["amiability"] - 0.01 * dt)

    def _follow(self, dt: float) -> None:
        """The game's follow attack: it walks us at the target until it is in reach."""
        t = self.monsters.get(self.follow) if self.follow is not None else None
        if t is None or t.died_at is not None:
            self.follow = None
            return
        d = math.hypot(t.x - self.x, t.y - self.y)
        if d <= 1.5:
            self.follow = None
            return
        step = min(d - 1.2, SPEED * dt)
        nx, ny = self.x + (t.x - self.x) / d * step, self.y + (t.y - self.y) / d * step
        if self.model.ok(tile(nx), tile(ny)):
            self.x, self.y = nx, ny
        else:
            self.follow = None        # a wall in the way: the follow attack gives up

    def _monster(self, m: Monster, now: float, dt: float) -> None:
        pet = self.pet
        if m.on_pet and pet is not None and not pet["dead"] and not m.critter:
            self._at_pet(m, pet, now, dt)
            return
        d = math.hypot(m.x - self.x, m.y - self.y)
        if d < 6 and not self.dead and not m.critter:
            if d > 1.2:          # charge
                step = min(d - 1.0, 3.0 * dt)
                nx, ny = m.x + (self.x - m.x) / d * step, m.y + (self.y - m.y) / d * step
                if self.model.ok(tile(nx), tile(ny)):
                    m.x, m.y = nx, ny
            elif now - m.hit_at >= 2.0:
                m.hit_at = now
                amount = int(900 * self.rnd.uniform(0.7, 1.3))
                self.seq += 1
                cast: dict[str, Any] = {"t": int(now * 1000), "caster": m.id, "seq": self.seq,
                                        "skill": "Level 1 Bite", "hits": [[ME, 3, amount]]}
                self._hurt(amount)
                if self.target_reports:
                    cast["targets"] = [[ME, int(max(0, self.hp))]]
                self.casts.append(cast)
        elif self.rnd.random() < dt / 3.0:
            nx = min(max(m.x + self.rnd.uniform(-2, 2), m.zone[0]), m.zone[2])
            ny = min(max(m.y + self.rnd.uniform(-2, 2), m.zone[1]), m.zone[3])
            if self.model.ok(tile(nx), tile(ny)):
                m.x, m.y = nx, ny

    def _at_pet(self, m: Monster, pet: dict[str, Any], now: float, dt: float) -> None:
        """A monster that goes for our pet: it walks up to it and bites it, every 2 s."""
        d = math.hypot(m.x - pet["x"], m.y - pet["y"])
        if d > 1.2:
            step = min(d - 1.0, 3.0 * dt)
            m.x, m.y = m.x + (pet["x"] - m.x) / d * step, m.y + (pet["y"] - m.y) / d * step
            return
        if now - m.hit_at < 2.0:
            return
        m.hit_at = now
        amount = int(2500 * self.rnd.uniform(0.7, 1.3))
        pet["hp"] -= amount
        self.seq += 1
        self.truth["pet_bitten"] = self.truth.get("pet_bitten", 0) + 1
        if pet["hp"] <= 0:
            pet["hp"], pet["dead"] = 0.0, True
            self.truth["pet_deaths"] = self.truth.get("pet_deaths", 0) + 1
        self.casts.append({"t": int(now * 1000), "caster": m.id, "seq": self.seq, "skill": "Level 1 Bite",
                           "hits": [[PET, 3, amount]], "targets": [[PET, int(pet["hp"])]]})

    def _hurt(self, amount: float) -> None:
        if self.dead:
            return
        self.hp -= amount
        if self.hp <= 0:
            self.die()

    def die(self) -> None:
        """Our character falls: HP 0 and the respawn window, as the game opens it."""
        self.hp = 0
        self.dead = True
        self.truth["deaths"] += 1
        self.held = {c: set() for c in self.held}
        self.follow = None
        self.target = None
        for beast in self.beasts:
            if beast["active"]:
                self.unfuse(beast)
        self.open_window("respawn", RESPAWN_ROWS, row=1)

    def open_window(self, kind: str, rows: list[str], row: int = 0) -> None:
        """A game window with one entry a row; the cursor keys move it, Enter picks, Esc closes."""
        self.dialog = {"kind": kind, "rows": [[t] for t in rows], "row": row, "col": 0}

    def respawn(self, city: bool = False) -> None:
        self.dead = False
        self.hp, self.mp = self.maxhp, self.maxmp
        self.dialog = None
        if city and self.city is not None:
            self.go_to(self.city[0], (self.city[1], self.city[2]))
            return
        self.x, self.y = self.home or self._start_cell()

    # ------------------------------------------------------------------ what the bot does
    def press(self, key: str) -> None:
        now = self.clock.time()
        if self.chat_open:
            return                    # the chat line has the keys: every press is lost
        if self.dialog is not None:
            self.window_key(key)
            return
        if self.dead:
            return
        if key == "enter" and self.target in self.chests:
            x, y = self.chests[self.target]
            if math.hypot(x - self.x, y - self.y) <= 4.5:
                self.open_window("chest", ["Open the chest"])
            return
        if key == PK_KEY:
            self.pk_mode = (self.pk_mode + 1) % len(settings.PK_MODES)
        elif key == TARGET_KEY:
            self.target_mode = (self.target_mode + 1) % len(settings.TARGET_MODES)
        elif key in ATTACK_KEYS:
            self._cast(ATTACK_KEYS.index(key), now)
        elif key.startswith("alt+") and key[4:] in ATTACK_KEYS:
            # the game's stationary attack (help: Alt+key), which the skill book presses for a
            # skill aimed from where we stand: the same cast
            self._cast(ATTACK_KEYS.index(key[4:]), now)
        elif key in ("1", "2", "3", "4", "5", "6", "7", "8", "9", "0"):
            self._hotkey(key)
        elif key == "t":
            self.points_seen = now          # the points key: the answer comes into `mem self`
        elif key == "shift+r":
            self.pet_vitals_seen = now
        elif self.beasts and key in ("up", "down", "left", "right", "rctrl"):
            self._panel_key(key)

    def window_key(self, key: str) -> None:
        """An open window takes the keys: the movement keys move its cursor (no walking)."""
        d = self.dialog
        assert d is not None
        if key in ("w", "s"):
            # the rows wrap, as the game's do (game.i.e/f): Up on the first goes to the last
            d["row"] = (d["row"] + (1 if key == "s" else -1)) % len(d["rows"])
        elif key == "esc":
            if d["kind"] != "respawn":     # the respawn window can't be closed, only answered
                self.dialog = None
                self.truth["windows_closed"] = self.truth.get("windows_closed", 0) + 1
        elif key == "enter":
            picked = d["rows"][d["row"]][0]
            if d["kind"] == "respawn" and "Respawn" in picked and "select" not in picked:
                self.respawn(city="City" in picked)
            elif d["kind"] == "chest" and self.chests.pop(self.target or 0, None):
                self.dialog, self.target = None, None
                self.bag["Arnebia"] += 9000
                self.truth["chests"] = self.truth.get("chests", 0) + 1

    def _cast(self, slot: int, now: float) -> None:
        if slot >= len(self.skills):
            return
        name, cd, dmg, reach, kind = self.skills[slot]
        if now < self.gcd_end or now < self.cooldown.get(name, 0):
            return
        if kind == "heal":
            self._heal(name, cd, dmg, now)
            return
        t = self.monsters.get(self.target) if self.target is not None else None
        if t is None or t.died_at is not None:
            return            # no target: the game refuses the cast, nothing is reported
        if math.hypot(t.x - self.x, t.y - self.y) > reach + 0.5:
            self.follow = t.id    # out of reach: the follow attack walks us there, no cast yet
            return
        self.gcd_end = now + GCD
        self.cooldown[name] = now + cd
        self.seq += 1
        amount = 0 if t.critter else int(dmg * self.rnd.uniform(0.8, 1.2))
        crit = not t.critter and self.rnd.random() < 0.1
        if crit:
            amount *= 2
        t.hp -= amount
        t.hit_by_us = True
        if t.critter:             # the server takes the cast and does nothing: no damage
            self.casts.append({"t": int((now + 0.2) * 1000), "caster": ME, "seq": self.seq,
                               "skill": "Level 5 " + name, "hits": [[t.id, 2, 0]]})
            return
        at = int((now + 0.2) * 1000)
        cast: dict[str, Any] = {"t": at, "caster": ME, "seq": self.seq, "skill": "Level 5 " + name,
                                "hits": [[t.id, 5 if crit else 3, amount]]}
        if self.target_reports:
            cast["targets"] = [[t.id, int(max(0, t.hp))]]
        self.casts.append(cast)
        self.truth["casts"] += 1
        self._hold_still(now)
        if t.hp <= 0:
            t.hp = 0
            t.died_at = now
            self.deaths.append([t.id, at])
            self.truth["kills"] += 1
            if t.on_pet:
                self.truth["pet_hunters_killed"] = self.truth.get("pet_hunters_killed", 0) + 1
            self.contribution += 5
            self.truth["contribution"] += 5
            if self.level < MAX_PLAYER_LEVEL:
                self.xp_needed = max(0, self.xp_needed - 3000)
            if self.rnd.random() < 0.6:
                item = self.rnd.choice(LOOT)
                n = 100 if item == "Arnebia" else 1
                self.bag[item] = self.bag.get(item, 0) + n
                self.truth["loot"] += 1
                self.load = min(self.maxload, self.load + 1)
            if self.target == t.id:
                self.target = None
        self.casts = self.casts[-256:]
        self.deaths = self.deaths[-256:]

    def _hold_still(self, now: float) -> None:
        """The client's own pause, from the cast's report on."""
        moving = any(k in MOVE for keys in self.held.values() for k in keys)
        self.walked["casts"] += 1
        self.walked["moving"] += moving
        if not self.cast_pause:
            return
        self.paused = (now + 0.2, now + 0.2 + self.cast_pause)
        self.walked["stood"] += moving
        if self.free_walk:
            self.walked["ended"] += 1
        elif moving:
            self.walked["stood_ms"] += int(1000 * self.cast_pause)

    def _heal(self, name: str, cd: float, amount: float, now: float) -> None:
        """A heal goes to the ally selected (our pet), else - a monster selected, or nothing - to
        us, as the game's own heals do."""
        self.gcd_end = now + GCD
        self.cooldown[name] = now + cd
        self.seq += 1
        pet = self.pet
        at = int((now + 0.2) * 1000)
        if pet is not None and self.target == PET and not pet["dead"]:
            pet["hp"] = min(pet["maxhp"], pet["hp"] + amount)
            self.truth["pet_heals"] = self.truth.get("pet_heals", 0) + 1
            row = [PET, int(pet["hp"])]
        else:
            self.hp = min(self.maxhp, self.hp + amount)
            self.truth["self_heals"] = self.truth.get("self_heals", 0) + 1
            row = [ME, int(self.hp)]
        cast: dict[str, Any] = {"t": at, "caster": ME, "seq": self.seq, "skill": "Level 5 " + name,
                                "hits": [[row[0], 3, int(amount)]]}
        if self.target_reports:
            cast["targets"] = [row]
        self.casts.append(cast)

    def _hotkey(self, key: str) -> None:
        item = self.hotkeys.get(key)
        if item:
            self.use(item)

    def use(self, item: str) -> bool:
        """One of the item used, from a hotkey or the bag (agent 40 `use <uid>`)."""
        if item == "Hearthstone" and self.city is not None:
            self.go_to(self.city[0], (self.city[1], self.city[2]))      # (instant, never used up)
            self.truth["stones"] = self.truth.get("stones", 0) + 1
            return True
        if self.bag.get(item, 0) > 0:
            self.bag[item] -= 1
            if item == PET_RED:
                if self.pet is not None and not self.pet["dead"]:
                    self.pet["hp"] = min(self.pet["maxhp"], self.pet["hp"] + 20000)
                self.truth["pet_potions"] = self.truth.get("pet_potions", 0) + 1
                return True
            if item == RICE:
                if self.pet is not None:
                    self.pet["amiability"] = min(100.0, self.pet["amiability"] + 30.0)
                self.truth["rice_rolls"] = self.truth.get("rice_rolls", 0) + 1
                return True
            self.truth["potions"] += 1
            if "Red" in item:
                self.hp = min(self.maxhp, self.hp + 20000)
            else:
                self.mp = min(self.maxmp, self.mp + 15000)
            return True
        return False

    def select(self, mid: int) -> str:
        if mid == PET and self.pet is not None and not self.pet["dead"]:
            self.target = mid
            return "selected"
        if mid in self.chests:
            self.target = mid
            return "selected"
        m = self.monsters.get(mid)
        if m is None or m.died_at is not None:
            return "error: %d isn't in sight" % mid
        if math.hypot(m.x - self.x, m.y - self.y) > self.select_reach:
            return "refused: %d is out of the target keys' reach" % mid
        if self.walls_block_select and not self.clear_line(m):
            self.truth["refused_selects"] = self.truth.get("refused_selects", 0) + 1
            return "refused: %d isn't in a clear line" % mid
        self.target = mid
        return "selected"

    def clear_line(self, m: Monster) -> bool:
        """The game's sight check: no wall between us and it (its own cell may be one)."""
        cells = list(self.model.line((tile(self.x), tile(self.y)), (tile(m.x), tile(m.y))))
        return all(self.model.ok(x, y) for x, y in cells[:-1])

    # ------------------------------------------------------------------ what the bot reads
    def entity(self, m: Monster) -> dict[str, Any]:
        return {"id": m.id, "kind": "monster", "side": -2, "name": m.name, "x": round(m.x, 3),
                "y": round(m.y, 3), "type": 0, "facing": 0, "hp": int(m.hp), "maxhp": m.maxhp}

    def me(self) -> dict[str, Any]:
        now = self.clock.time()
        me: dict[str, Any] = {"id": ME, "kind": "player", "side": 1, "name": NAME, "x": round(self.x, 3),
                              "y": round(self.y, 3), "type": 0, "facing": 0, "hp": int(self.hp),
                              "maxhp": self.maxhp}
        if self.free_walk:
            me["freewalk"] = True
        if self.sheet is not None and self.sheet_seen is not None:
            me["sheet"] = dict(self.sheet, age=int(now - self.sheet_seen))
        if self.vitals_seen is not None:
            me["vitals"] = {"hp": int(self.hp), "mp": int(self.mp), "buffs": 0, "debuffs": 0,
                            "age_ms": int(1000 * (now - self.vitals_seen))}
        pet = self.pet
        if self.points_seen is not None:
            # the points key's answer, "points;fusion[;amiability]" as the game sends it
            me["points"] = {"raw": "0", "n": 0, "fusion": round(self.fusion, 1) if self.beasts else 100.0,
                            "age_ms": int(1000 * (now - self.points_seen))}
            if pet is not None and not pet["dead"]:
                me["points"]["pet"] = round(pet["amiability"], 1)
        if pet is not None and self.pet_vitals_seen is not None:
            me["pet_vitals"] = {"hp": int(pet["hp"]), "mp": int(pet["mp"]),
                                "age_ms": int(1000 * (now - self.pet_vitals_seen))}
        return me

    def entities(self) -> list[dict[str, Any]]:
        out = [self.entity(m) for m in self.monsters.values()
               if math.hypot(m.x - self.x, m.y - self.y) < 40]
        out += [{"id": k, "kind": "monster", "side": -2, "name": "Chest", "x": x, "y": y, "type": 0, "facing": 0,
                 "hp": 19998239, "maxhp": 20000000}
                for k, (x, y) in self.chests.items() if math.hypot(x - self.x, y - self.y) < 40]
        pet = self.pet
        if pet is not None and not pet["dead"]:
            out.append({"id": PET, "kind": "player", "side": 1, "name": "Wild Eagle Sky belongs to " + NAME,
                        "x": round(pet["x"], 3), "y": round(pet["y"], 3), "type": 0, "facing": 0,
                        "hp": int(pet["hp"]), "maxhp": pet["maxhp"]})
        return out

    def state(self) -> dict[str, Any]:
        return {"ok": True, "map": {"id": self.map_id, "name": self.model.name}, "self": self.me(),
                "entities": self.entities()}

    def bag_rows(self) -> list[dict[str, Any]]:
        return [{"name": k, "count": v} for k, v in self.bag.items() if v > 0]

    def type_of(self, name: str) -> int:
        return self.types.setdefault(name, 5000 + len(self.types))

    def bag_full_rows(self) -> list[dict[str, Any]]:
        """`mem bagfull`: each stack with its uid and item type (what hotkeys point at)."""
        return [{"uid": 900000 + self.type_of(k), "type": self.type_of(k), "name": k, "count": v, "flag": 0}
                for k, v in self.bag.items() if v > 0]

    def slots(self) -> dict[str, list[int]]:
        """`mem slots`: hotkey slot -> [item type, bag uid], for the potions on the bar."""
        return {k: [self.type_of(n), 900000 + self.type_of(n)] for k, n in self.hotkeys.items() if self.bag.get(n)}


class Events:
    """The game's own surprises, each a chance per game minute (0 = never). Every one is a problem
    a real night ran into; test_soak.py says which. A new long-run bug becomes a new event here."""

    def __init__(self):
        self.critter = 0.0        # a monster nobody can damage turns up (town ducks and hens)
        self.popup = 0.0          # a window the bot didn't open: a team invite
        self.chatbox = 0.0        # the game's chat line opens and swallows every key
        self.busy = 0.0           # the game is busy for a moment (a map loading): readings fail
        self.freeze = 0.0         # the game runs out of memory and freezes (agent 36 `health`)
        self.pack = 0.0           # several monsters at once on us
        self.happened: dict[str, int] = {}


class Faults:
    """Trouble on demand, each a chance per request (0 = never). The server applies them."""

    def __init__(self, seed: int = 11):
        self.rnd = random.Random(seed)
        self.drop = 0.0           # close the connection instead of answering
        self.delay = 0.0          # the game stalls: game time jumps 1-4 s before the answer
        self.garble = 0.0         # an answer that isn't JSON
        self.kill = 0.0           # our character dies
        self.fill_bag = 0.0       # the bag is suddenly full
        self.done: dict[str, int] = {}

    def roll(self, name: str) -> bool:
        chance = getattr(self, name)
        if chance and self.rnd.random() < chance:
            self.done[name] = self.done.get(name, 0) + 1
            return True
        return False


class SimGame:
    """The server: one port file in run_dir, one thread per connection, one lock for the world."""

    def __init__(self, run_dir: str, map_id: int = 1503, clock: SimClock | None = None, seed: int = 7,
                 monsters: int = 12, *, level: int = 60):
        import time
        self.clock = clock or SimClock(time.time())
        self.world = World(map_id, self.clock, seed=seed, monsters=monsters, level=level)
        self.faults = Faults(seed + 4)
        self.lock = threading.RLock()
        self.secret = secrets.token_hex(8)
        self.run_dir = run_dir
        self.unknown: dict[str, int] = {}          # commands this simulator can't answer yet
        self.requests: dict[str, int] = {}
        self.connections: list[socket.socket] = []
        self.errors: list[str] = []
        self.free_walk_asked: list[str] = []         # every `freewalk` command: "on", "off" or "" (the counts)
        self.closed_holding: list[list[str]] = []    # keys a connection still held when it closed
        self.threads: list[threading.Thread] = []     # one per connection
        self._next_conn = 0
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        os.makedirs(run_dir, exist_ok=True)
        self.port_file = os.path.join(run_dir, "agent.%d.port" % os.getpid())
        with open(self.port_file, "w", encoding="utf-8") as f:
            f.write("%d %d %s" % (self.port, os.getpid(), self.secret))
        self._stop = threading.Event()
        self.at: list[tuple[float, Any]] = []      # (game time, callback): measurements during a run
        # The real agent drops a connection that has asked nothing for 120 s (StateServer.IDLE_MS);
        # a test sets this to have the pretend game do the same (game seconds), None = never.
        self.idle_drop: float | None = None
        self._asked: dict[int, float] = {}          # connection -> when it last asked something
        self.thread = threading.Thread(target=self._accept, daemon=True, name="simgame-accept")
        self.thread.start()

    def close(self) -> None:
        self._stop.set()
        try:
            self.server.close()
        except OSError:
            pass
        for c in list(self.connections):
            try:
                c.close()
            except OSError:
                pass
        try:
            os.remove(self.port_file)
        except OSError:
            pass
        # Joined, not just ended: since Python 3.13 a Thread keeps its OS thread handle until it is
        # joined (or freed), so a test holding finished games would read as a handle leak.
        for t in [self.thread] + self.threads:
            t.join(2.0)

    def held_keys(self) -> set[str]:
        with self.lock:
            return set[str]().union(*self.world.held.values()) if self.world.held else set()

    # ------------------------------------------------------------------ connections
    def _accept(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _addr = self.server.accept()
            except OSError:
                return
            self._next_conn += 1
            self.connections.append(conn)
            t = threading.Thread(target=self._serve, args=(conn, self._next_conn), daemon=True,
                                 name="simgame-conn")
            self.threads.append(t)
            t.start()

    def _serve(self, conn: socket.socket, cid: int) -> None:
        f = conn.makefile("rb")
        line = "?"                         # the request being answered, for an error report
        try:
            first = f.readline().decode("utf-8").strip()
            if first != "auth " + self.secret:
                conn.sendall(b"refused: send 'auth <secret>' first\n")
                return
            conn.sendall(b"ok\n")
            with self.lock:
                self.world.held[cid] = set()
            for raw in f:
                line = raw.decode("utf-8").strip()
                reply = self._answer(line, cid)
                if reply is None:          # a dropped connection
                    return
                conn.sendall((reply + "\n").encode("utf-8"))
        except OSError:
            pass
        except Exception as e:             # a bug in the simulator: the test reports it
            self.errors.append("%s: %r" % (line, e))
        finally:
            try:
                f.close()            # the reader holds the socket open until it is closed too
            except OSError:
                pass
            with self.lock:
                left = self.world.held.pop(cid, None)    # the agent lets go of a closed connection's keys
                if self.world.free_walk:
                    self.world.free_walk.discard(cid)    # ... and walks as the game does again
                if left:
                    self.closed_holding.append(sorted(left))  # ... but the bot should have, itself
            try:
                conn.close()
            except OSError:
                pass
            if conn in self.connections:
                self.connections.remove(conn)

    def _answer(self, line: str, cid: int) -> str | None:
        now = self.clock.time()
        last = self._asked.get(cid, now)
        self._asked[cid] = now
        if self.idle_drop is not None and now - last > self.idle_drop:
            return None               # idled out, as the agent drops a quiet controller
        self.clock.advance(ROUND_TRIP)
        while self.at and self.clock.time() >= self.at[0][0]:
            _t, call = self.at.pop(0)
            call()
        verb = line.split(" ", 1)[0]
        self.requests[verb] = self.requests.get(verb, 0) + 1
        with self.lock:
            w = self.world
            if self.faults.roll("drop"):
                return None
            if self.faults.roll("delay"):
                # the game hangs for seconds: time passes, but nothing in it moves meanwhile
                w.update()
                self.clock.advance(w.rnd.uniform(1.0, 4.0))
                w.last = self.clock.time()
            if self.faults.roll("kill"):
                w.die()
            if self.faults.roll("fill_bag"):
                w.load = w.maxload
            if not w.frozen:          # a frozen game: nothing moves any more
                w.update()
            reply = self._handle(line, cid, w)
            if self.faults.roll("garble"):
                return reply[: max(1, len(reply) // 2)] + "\x00garbled"
            return reply

    # ------------------------------------------------------------------ the commands
    # Fixed answers: what the agent says to these whatever the game is doing.
    PLAIN = {"version": "mwagent 43", "arm": "armed", "keys": "ready (sim)", "phrase": "set"}
    version = 43              # the agent version the pretend game answers (a test may raise it)

    def _handle(self, line: str, cid: int, w: World) -> str:
        parts = line.split()
        verb = parts[0] if parts else ""
        arg = parts[1] if len(parts) > 1 else ""
        if verb == "version":
            return "mwagent %d" % self.version
        if verb in self.PLAIN:
            return self.PLAIN[verb]
        do = getattr(self, "_cmd_" + verb, None)
        if do is None:
            self.unknown[line[:40]] = self.unknown.get(line[:40], 0) + 1
            return json.dumps({"ok": False, "error": "unknown command (simulator): " + verb})
        return do(arg, cid, w)

    def _ms(self) -> int:
        return int(self.clock.time() * 1000)

    def _cmd_guardmods(self, arg: str, cid: int, w: World) -> str:
        return "off" if arg == "off" else "on"

    def _cmd_freewalk(self, arg: str, cid: int, w: World) -> str:
        if w.free_walk is None:
            return "unknown command: freewalk"
        self.free_walk_asked.append(arg)
        if arg == "on":
            if w.walked["back"] >= 5:
                return "refused: the server puts our character back"
            w.free_walk.add(cid)
        elif arg == "off":
            w.free_walk.discard(cid)
        else:
            return json.dumps({"ok": True, "on": bool(w.free_walk), **w.walked})
        return "on" if w.free_walk else "off"

    def _cmd_speech(self, arg: str, cid: int, w: World) -> str:
        return "on" if arg in ("", "on") else "off"

    def _cmd_health(self, arg: str, cid: int, w: World) -> str:
        return json.dumps({"ok": True, "oom": w.frozen, "oom_where": "Timer-1" if w.frozen else "", "threads": 40})

    def _cmd_mem(self, arg: str, cid: int, w: World) -> str:
        if self.clock.time() < w.busy_until and arg in ("", "state", "self", "map"):
            return json.dumps({"ok": False, "error": "busy: the map is loading"})
        return self._mem(arg, w)

    def _cmd_casts(self, arg: str, cid: int, w: World) -> str:
        since = int(arg or 0)
        return json.dumps({"now": self._ms(), "casts": [c for c in w.casts if c["t"] > since],
                           "deaths": [d for d in w.deaths if d[1] > since]})

    def _cmd_key(self, arg: str, cid: int, w: World) -> str:
        w.press(arg)
        return "tapped %s" % arg

    def _cmd_slot(self, arg: str, cid: int, w: World) -> str:
        w.press(ATTACK_KEYS[int(arg) - 1])
        return "pressed %s" % arg

    def _cmd_keydown(self, arg: str, cid: int, w: World) -> str:
        if w.dialog is not None:      # a window has the keys: held, but it doesn't walk
            w.window_key(arg)
        w.held.setdefault(cid, set()).add(arg)
        return "down %s" % arg

    def _cmd_keyup(self, arg: str, cid: int, w: World) -> str:
        w.held.setdefault(cid, set()).discard(arg)
        return "up %s" % arg

    def _cmd_keysup(self, arg: str, cid: int, w: World) -> str:
        n = len(w.held.get(cid, set()))
        w.held[cid] = set()
        return "released %d" % n

    def _cmd_select(self, arg: str, cid: int, w: World) -> str:
        return w.select(int(arg))

    def _cmd_use(self, arg: str, cid: int, w: World) -> str:
        name = next((r["name"] for r in w.bag_full_rows() if r["uid"] == int(arg)), None)
        if name is None:
            return "error: no item %s in the bag" % arg
        return "used" if w.use(name) else "error: none left"

    def _cmd_ask(self, arg: str, cid: int, w: World) -> str:
        if arg == "vitals":
            w.vitals_seen = self.clock.time()
        elif arg == "sheet":
            w.ask_sheet()
        elif arg == "petvitals":
            w.pet_vitals_seen = self.clock.time()
        else:
            return "error: ask vitals|petvitals|sheet"
        return "asked"

    def _cmd_dialog(self, arg: str, cid: int, w: World) -> str:
        if w.dialog is None:
            return json.dumps({"ok": True, "open": 0})
        rows = [[{"text": t} for t in row] for row in w.dialog["rows"]]
        return json.dumps({"ok": True, "open": 1, "top": {"rows": rows, "row": w.dialog["row"], "col": 0}})

    def _cmd_input(self, arg: str, cid: int, w: World) -> str:
        return json.dumps({"ok": True, "open": w.chat_open, "mode": 5 if w.chat_open else 0})

    def _cmd_said(self, arg: str, cid: int, w: World) -> str:
        return json.dumps({"now": self._ms(), "said": []})

    # the farm's "out of range" sound (engine/refusals.py): the pretend game plays no sounds
    def _cmd_soundlisten(self, arg: str, cid: int, w: World) -> str:
        return json.dumps({"hooked": True, "watch": "off", "mute": "off", "reason": "", "observed": 0,
                           "dropped": 0, "live_muted": 0, "unsupported": 0})

    def _cmd_sounds(self, arg: str, cid: int, w: World) -> str:
        return json.dumps({"now": 0, "events": [], "lost": False})

    def _cmd_chat(self, arg: str, cid: int, w: World) -> str:
        """The chat channels' lines: nobody talks in the pretend game, and no chest is announced."""
        return json.dumps({"ok": True, "last": 0, "room": "", "chat": []})

    def _cmd_report(self, arg: str, cid: int, w: World) -> str:
        return "{}"               # agent 76: no end-of-dungeon report (the pretend caves send none)

    def _cmd_team(self, arg: str, cid: int, w: World) -> str:
        return json.dumps({"now": self._ms(), "members": []})

    def _cmd_wear(self, arg: str, cid: int, w: World) -> str:
        return json.dumps({"now": self._ms(), "wear": []})

    def _cmd_typeesc(self, arg: str, cid: int, w: World) -> str:
        if w.chat_open:
            w.chat_open = False
            w.truth["chat_closed"] = w.truth.get("chat_closed", 0) + 1
        return "escaped"

    def _cmd_pms(self, arg: str, cid: int, w: World) -> str:
        return json.dumps({"last": 0, "pms": []})

    def _mem(self, which: str, w: World) -> str:
        j = json.dumps
        if which in ("", "state"):
            s = w.state()
            if which == "":
                s.update(bag=w.bag_rows(), slots=w.slots(), modes=self._modes(w), ui=self._ui(w))
            return j(s)
        if which == "self":
            return j(w.me())
        if which == "map":
            return j({"id": w.map_id, "name": w.model.name})
        if which == "entities":
            return j(w.entities())
        if which == "bag":
            return j(w.bag_rows())
        if which == "slots":
            return j(w.slots())
        if which == "modes":
            return j(self._modes(w))
        if which == "ui":
            return j(self._ui(w))
        if which == "skills":
            return j({"combat": [{"id": i + 1, "name": s[0]} for i, s in enumerate(w.skills)],
                      "attack_keys": {str(i + 1): i + 1 for i in range(len(w.skills))},
                      "talents": [{"id": 900 + i, "b": 1, "name": t} for i, t in enumerate(w.talents)]})
        if which == "beasts":
            return j(w.beasts)
        if which == "bagfull":
            return j(w.bag_full_rows())
        if which == "pets":
            pet = w.pet
            return j([] if pet is None else [{"id": PET, "name": PET_NAME,
                                              "usable_at": 2e9 if pet["dead"] else -1}])
        if which == "equipment":
            return j([])
        self.unknown["mem " + which] = self.unknown.get("mem " + which, 0) + 1
        return j({"ok": False, "error": "unknown section: " + which})

    @staticmethod
    def _modes(w: World) -> dict[str, Any]:
        return {"target": w.target_mode, "pk": w.pk_mode, "pk_locked": False, "options": 0,
                "swap_attack": False, "auto_lock_target": False, "skip_enemy_corpses": False}

    @staticmethod
    def _ui(w: World) -> dict[str, Any]:
        return {"panel": w.panel, "category": 0, "cursor": w.cursor, "target": w.target,
                "dialogs": 1 if w.dialog else 0, "attack_page": 0}


# ---------------------------------------------------------------------- the soak harness
class Soak:
    """One run of the real bot (engine.runner.Run, the script given) against a SimGame, with a
    real-time watchdog: a run that hasn't ended after `watchdog` seconds is stopped and counted
    as hung. Measurements: `mark(minutes, callback)` calls back at that game minute."""

    def __init__(self, game: SimGame, script: str, watchdog: float = 300.0):
        from unclefarmer.engine.runner import Run
        self.game = game
        import collections
        # the last lines, and every line worth asserting on; not all of a night's lines, or the
        # harness itself would be the memory that grows
        self.lines: Any = collections.deque(maxlen=2000)
        self.flagged: list[str] = []
        self.reasons: list[str] = []
        self.timed_out = False
        self.run = Run(script, "soak", os.getpid(), on_log=lambda line, speak, r: self._log(line),
                       on_done=lambda why, r: self.reasons.append(why), clock=game.clock)
        self.watchdog = watchdog
        self.wall = 0.0

    FLAG = ("stuck", "unexpected error", "couldn't", "lost the connection", "Traceback")

    def _log(self, line: str) -> None:
        self.lines.append(line)
        if any(f in line for f in self.FLAG):
            self.flagged.append(line)

    def mark(self, minutes: float, call: Any) -> None:
        self.game.at.append((self.run.started + 60 * minutes, call))
        self.game.at.sort(key=lambda a: a[0])

    def go(self) -> Soak:
        import time

        def hung():
            self.timed_out = True
            self.run.stop()
        timer = threading.Timer(self.watchdog, hung)
        timer.daemon = True
        timer.start()
        t0 = time.perf_counter()
        try:
            self.run.run()            # in this thread: what the Run thread does, start to end
        finally:
            timer.cancel()
            self.wall = time.perf_counter() - t0
        return self

    @property
    def reason(self) -> str:
        return self.reasons[-1] if self.reasons else ""

    def said(self, text: str) -> list[str]:
        """Lines with text in them: every one for a FLAG word, else among the last 2000."""
        pool = self.flagged if any(f in text for f in self.FLAG) else self.lines
        return [line for line in pool if text in line]

    def results(self) -> dict[str, Any]:
        return self.run.tally.result() if self.run.tally else {}


def handles() -> int:
    """This process's open handles (Windows) or file descriptors: what a leak would grow."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k32.GetProcessHandleCount.restype = wintypes.BOOL
        n = wintypes.DWORD()
        if not k32.GetProcessHandleCount(k32.GetCurrentProcess(), ctypes.byref(n)):
            raise OSError(ctypes.get_last_error(), "GetProcessHandleCount failed")
        return int(n.value)
    return len(os.listdir("/proc/self/fd"))


def errors_logged() -> str:
    """Everything the app logged as a crash: errors.log, and the ERROR lines (with their traceback) of
    the character logs, where a run's crash goes once it knows its character."""
    path = os.path.join(paths.LOGS, "errors.log")
    found = [open(path, encoding="utf-8").read()] if os.path.exists(path) else []
    for name in applog.character_files(paths.LOGS):
        keep = False
        with open(name, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line[:1].isdigit():
                    keep = " ERROR " in line[:40]
                if keep:
                    found.append(line)
    return "".join(found)
