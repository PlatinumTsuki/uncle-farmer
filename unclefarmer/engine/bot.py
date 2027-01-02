"""The bot: reads the game, walks, travels, fights and heals.

Everything it does to the game is a key press through the agent (the game's own key handler);
everything it knows comes from the game's own objects (the agent's `mem`). Every loop checks the
stop flag, so Stop takes effect within a fraction of a second, and every held key is released.

The Bot is put together from one mixin per job (engine/botparts): reading the game, keys,
health and potions, walking, the bag, travel, NPC dialogs, fighting and farming. Each part
calls the others through self.
"""

from __future__ import annotations

import queue
import threading
from typing import Any

from .. import trust
from ..clock import CLOCK, Clock, StopFlag
from ..link import GameLink
from . import chests, fieldnotes, hazards, repair
from .kills import KillTracker
from .botparts.base import (CONFIRM, DIRECTIONS, NPC_HP, Respawned, Stopped, potion_kind, skill_things,
                            snap_map)
from .botparts.reading import ReadingMixin
from .botparts.keys import KeysMixin
from .botparts.health import HealthMixin
from .botparts.walking import WalkingMixin
from .botparts.bag import BagMixin
from .botparts.travel import TravelMixin
from .botparts.dialogs import DialogsMixin
from .botparts.fighting import FightingMixin
from .botparts.farming import FarmingMixin
from .botparts.parts import Log

__all__ = ["Bot", "CONFIRM", "DIRECTIONS", "NPC_HP", "Respawned", "Stopped", "potion_kind", "skill_things",
           "snap_map"]


class Bot(ReadingMixin, KeysMixin, HealthMixin, WalkingMixin, BagMixin, TravelMixin, DialogsMixin,
          FightingMixin, FarmingMixin):
    """One character's bot: everything it does to the game goes through link (the agent)."""

    def __init__(self, link: GameLink, profile: dict[str, Any], log: Log, stop_event: StopFlag,
                 clock: Clock | None = None) -> None:
        self.clock = clock or CLOCK
        self.a = link
        self.p = profile
        self.log = log
        self.stop_event = stop_event
        self.started = self.clock.time()
        self.kills = 0
        self.kill_tracker = KillTracker(link)   # kills from the game's own reports (agent v30)
        self.mob_names = {}           # monster id -> name, for the log line when it dies
        self.counted = {}             # monster id -> when it was counted as our kill
        self.last_hp_key = 0.0
        self.last_mp_key = 0.0
        self.pet_vitals_at = 0.0
        self._init_health_done = False
        self._init_health_started_at = None
        self.init_pet_done = False
        self.init_pet_id = None
        self.init_pet_started_at = None
        self.pet_seen_hp = None
        self.pet_attack_until = -1e9
        self.pet_mp_low = False
        self._combat_vitals_armed = False
        self._attack_vitals_until = -1e9
        self.mp_added = 0.0
        self.mp_share = None      # MP percent: the last sheet reading plus potions drunk since
        self.heal_lacks_mp = False  # no magic for the class's quick heal, as last looked
        self.heal_magic: tuple[float, float] | None = None    # (MP, max MP) the heal skills go by, last looked
        self.last_sheet = 0.0
        self.low_since = None
        self.stuck_in_a_row = 0
        self.skip = {}            # monster id -> ignore until
        self.skip_names = {}      # (map id, name) -> ignore until: things that can't be attacked
        self.killed_kinds = set() # (map id, name) we have killed: attackable, whatever one of them does
        self.approaching = False  # walking up to a fight's target
        self.walk_steps = {}      # targets()' walking distances, for the field log
        self.picked = None        # the farm loop's pick, written to the field log after its fight
        self.field_record = None
        self._potions_had = {}    # kind -> the bag held some this run
        self._potions_out = {}    # kind -> when the bag first read none
        self._potions_warned = set()
        self._potions_warned_out = set()
        self.practising_without: list[str] = []   # out of these, practising in a secret room (runner's place)
        self.farm_over_at: float | None = None    # ... when that farm ended: its minutes are counted to there
        self._potions_stopped = False
        self.watches = []         # (condition callable, message) checked all the time
        self.last_me = None
        self.in_fight = False     # fighting now: walking inside a fight must not trigger fight-back
        self.finishing = False    # on the run's last way (finish): no trip to a blacksmith, no gear stop
        self.last_hp = None       # HP at the previous step of a walk, to notice being hit
        self.modes_done = False   # set_modes() has run at least once this run
        self.save_profile = None  # set by the runner: saves what the bot learns (hearthstone home)
        # the Before farming list's steps, by their number in it: what a run opened again must not
        # start over (XP loser, "lose"); step_place is the one of the step running (run_stage)
        self.before_places: dict[str, Any] | None = None
        self.step_place: dict[str, Any] | None = None
        self.restocked_once = False
        self.beasts_refused = {}      # fusion beast id -> don't try again before (time)
        self.last_combat = 0.0        # end of the last fight (the server keeps us "in combat" a while)
        self.fight_began = 0.0        # when the fight under way began (the outermost one)
        self.fought_seconds = 0.0     # seconds spent in fights that are over, this run (repair)
        self.last_attacked = 0.0      # a monster's cast last struck us or our pet, or our HP fell
        self.last_death = 0.0         # when we last died (no fusion beast goes on just after: beasts)
        self.hp_seen = None           # our HP at the last look_after, to notice it falling
        self.pets_refused = {}        # pet id -> don't try to summon before (time)
        self.following: str | None = None   # the player a follow run stays with
        self.follow_buffs = False           # following, and the leader's `buff` message turned buffs on
        self.farming_on: int | None = None  # the farm loop's map (may_flee, boss watch), None off the farm
        self.dying_on_purpose = False       # the experience loser's walk: no potions, no fights
        self.coming = False               # walking up to a player who called (follow.come_to)
        self.held_inside = False          # the run stopped inside a dungeon or a wedding hall (dungeonhold)
        self.follow_opts: dict[str, Any] = {}   # a script line's options for that follow (engine/followopts.py)
        self.team_ask_at = 0.0            # when follow next asks the team phrase where its player is
        self.deaths = 0
        self.dead_noted = False
        self.skillbook = None         # combat.SkillBook, read from the game at the first fight
        self.last_vitals_key = 0.0    # the own-HP key (R): HP and MP from the server, no window
        self.last_points_key = 0.0    # the accumulation-points key (T): rage, marks, combos
        self.mp_seen = 0.0            # when the MP reading in use arrived
        self._mp_spent_at = 0.0       # when between-fight support last cast an MP-spending skill
        self.maxmp = 0                # max MP, from the last character sheet seen
        self.mp_peak = 0              # highest MP read this run: the maximum until a sheet is seen
        self.load_share = None        # bag load percent at the last sheet reading
        self.load_seen = []           # (sheet time, kills, load) near the full mark: bag_stalled's history
        self.last_popup_check = 0.0
        self.tally = None             # stats.Tally: what this run earned, when the runner keeps one
        self.paused = threading.Event()   # the Pause button or a trusted player's "pause": hold still until cleared
        self.requests = queue.Queue()     # things asked for by private message, done at a safe moment
        self.held = set()                 # keys held down right now
        self.doing_request = False
        self.trusted = trust.Trusted()    # names or ids whose team invites are accepted
        self.gear = repair.Gear()         # wear warnings and repairs
        self.chests = chests.Chests()     # the chests opened, and those left alone a while
        self.struck_notes = fieldnotes.Struck()   # monster casts on us and stuck walks, to the field log
        self.resting = False              # standing still to get HP back: a heal skill tops up to rest_until
        self.start_place = None           # (map, x, y) where the run started
        self.start_name = None            # the name the game gives that map
        self.drop_keep = None             # minutes of drop time this run saves (keep_drop), else the profile's
        self.level_keep = None            # experience before the next level this run stops at (keep_level), else the profile's
        self.daily_stop_at = 0.0          # epoch seconds: the run ends then, whatever it is doing
        self.daily_reset = ""             # the game's day reset, "HH:MM" on this computer's clock
        self.daily_done = False
        self.day_pending = False
        self.dungeons_too = False         # dungeons and public farming both: the day's limits skip only the latter
        self.public_off = ""              # ... "day" or "drop" once met (engine/dungeonday.py)
        self.public_said = False          # ... and said
        self.drop_free = False            # farming a confirmed dungeon: neither the drop time nor the daily stop
        self.end_place = ("start",)       # where any end of the run goes: script end_at / the plan
        self.team_at_end = False          # a farming run: its end hands the team over or stays (Team tab)
        self.check_only = False           # nothing but "Check only" lines: ends where it read, keeps a dungeon
        self.tool_run = False             # a Tools job: not moved by it, the character isn't moved at its end
        self.starting_up = False          # at the start of a plan or script (the chores' tries, activities)
        self.chore_problems: list[str] = []   # the chores of the last chores run something went wrong with
        self.chores_cut = 0.0             # the daily stop of chores a death cut short (chorerules.past_the_stop)
        self.chores_due = 0.0             # ... the daily stop of chores under way (chorerules.at_the_stop)
        self.chores_tried: set[tuple[str | None, str, str]] = set()   # (who, chore, day) counted a try by this run
        self.walk_left = None            # steps still to walk on this map, on a trip (None: not known)
        self.walk_target = None           # (map, cell) of the walk under way, for walk_left
        self.walk_leaves = False          # ... it heads out of the map
        self.short_walk = ""              # a walk the player asked for that ended short (walk_gave_up)
        self.player_here = False          # this run is the walking assistant's: the player is at the keyboard
        self.walk_only = False            # the walking assistant (go): Swift beast all the way, no fights
        self.walk_into_zones = False      # the Walk to window's run: it may walk into a danger zone
        self.home_errand = False          # a message's `home`: never into a poisoned map without its talent
        self.keyboard_tool = False        # a keyboard tool's run: never walked off a poisoned map
        # Travel and supplies: what a trip and a restock know, created here in one place (master plan,
        # Phase 5). Readers that still pass getattr a default must pass these same values
        # (tests/test_run_state.py).
        self.traveling = False            # on a trip (travel()): mounts, poison crossings, no farm fights
        self.chest_hunting = False        # a chest hunt's walk: a trip's mount, but the farm map's boss stop and flight
        self.readying_dungeon = False     # at a dungeon's door: long buffs go up (combat.buffs_between_fights)
        self.on_farm_run = False          # this run is a farming one (travel checks restocking on the way)
        self.team_at_end = False          # the run ends with the Team tab's gestures (runner.TEAM_AT_END_TOOLS)
        self.farmed = False             # it got to its farming map: the after-stop actions may run
        self.crossing_poison = False      # walking through Polson Wetland's poison right now
        self.warned_poison = False        # said once that crossing it needs the talent
        self.ways_out = {}                # {map we couldn't plan out of: (where its way out led, cell)}
        self.rides_too_high = {}          # {transport id: the level it needs}: left out of plans this run
        self.told_stale_zones = set[tuple[int, str]]()   # the danger zones said not to match their map this run
        self.zone = hazards.ZoneState()   # the danger zones: walking out of one, what was said
        self.told_too_high = set[Any]()   # the rides above our level said so far this run
        self.restocking = False           # a restock trip is under way
        self.restock_looked = 0.0         # when the restock rules were last looked at while farming
        self.restock_town = None          # the one town (map) a restock trip does its errands in
        self.restock_failed = {}          # {item: (when, how many)} that couldn't be bought or taken out
        self.restock_skipped = set()      # items a restock left out this run (said once)
        self.storehouse_lacks = set()     # items the storehouse had none of this run
        self.supply_told = set()          # supply problems already said this run
        self.reserve_told = set()         # what the arnebia reserve has been said about this run (town._say_reserve)
        self.restock_cut = set()          # items whose purchase the reserve cut or refused in the restock under way
        self.restock_unread = False       # the restock under way found the bag unreadable at a shop
        self.potion_slots = None          # (when, keys...) the potion hotkeys were last read
        self._dists = None                # (map, cell, model, steps from that cell): walk_dist's search
        self.farm_filter = None           # (area, only, skip, avoid) while farming: what counts as a target
        self.walk_on_to = None            # ... for one fight of the farm loop: whom it may be carried on towards
        self.free_walk = None             # the client's pause after a cast skipped (the runner sets it: freewalk)
        self.free_walk_box = None         # ... and the character's box for it, looked at while the run goes on
        self.walk_count = None            # what the agent counted of it, this farm
        self.look_early = None            # a walk's extra looks (a fight carried on while walking)
        self.walk_heal = None             # ... on its walk: a pet heal waits for the keys to be let go
        self.spot_no_go: list[tuple[float, float, float]] = []   # the farming spot's no-go circles (farm)
        self.gang_base = None             # (map id, gang name) of the named gang entered this run
        self.vip_refused = False          # a ride's free VIP entry took us nowhere: fares from now on
        self.in_instance = False          # farming a dungeon: no trips out, no resting, leaving ends it
        self.pack_min = 3                 # monsters close together that make an area skill worth it
        self.timing = None                # phase -> seconds this hour (farm sets it up; see timed())
        self._phases = []                 # [phase, started, seconds of inner phases] of the phases running
