"""App settings (settings.json) and character profiles (profiles/<character>.json)."""

from __future__ import annotations

import copy
import glob
import os
import re
import shutil
import threading
from collections.abc import Callable, Collection, Mapping
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, ValidationError

from . import applog, filelock, jsonio as json, lostmark, paths
from .i18n import _

APP_DEFAULTS: dict[str, Any] = {
    "chat_filters": [],        # visibility only: chat messages themselves are never saved
    "language": "en",
    "language_prompted": False,
    "game_folder": "",
    "speak": True,            # announce important events through NVDA when it is running
    "last_run": "",           # what was selected to run last time
    "last_runs": {},          # character -> what it ran last ("plan:name"), for several games at once
    "favorites": {},          # "1", "2", "3" -> the plan or script of Run, Start favorite ("plan:name")
    "game_speech": "running",  # silence the game's own speech: "running" (while a bot runs), "always", "never",
                               # or "front" (each game talks only while its window is in front)
    "speech_no_cut": False,   # the game's own lines no longer cut off what NVDA is reading (agent 94)
    "fix_voice": True,        # mend the game's voice message player (off: deep, slow voices come back, as the game has it)
    "other_keys": True,       # keys other programs send (NVDA Remote, a controller mapper) count in the game (off: dropped, as the game has it)
    "results_speak": "end",   # speak a run's results: "end" (once, when it stops) or "never"
    "results_every": 0,       # minutes between spoken progress lines while running (0 = never)
    "daily_stop": True,       # every run ends at the daily stop time, before the game's day turns over
    "daily_stop_at": "",      # "HH:MM" on this computer's clock; empty = the drop reset (00:00 GMT) - 10 min
    "after_stop": "nothing",  # when farming stops by itself (never after Stop): nothing | close_game | shutdown
    "restart_lost_games": True,  # a game lost mid-run (closed, frozen) is opened again and the run carries on
    # several games at the login screen: a start nobody pressed (a schedule, a run carried on, a script waiting
    # for its game) takes one Uncle Farmer opened, or opens one; never one the player opened
    "login_own_games": False,
    "keep_awake": True,       # Windows doesn't sleep while the bot works or a schedule waits (the screen may turn off)
    "pause_reminder": False,  # a sound and a line every pause_reminder_minutes while a run stays paused
    "pause_reminder_minutes": 5,
    "alarm_sound": False,     # a sound when something goes wrong (gui/mainparts/alerts.py)
    "alarm_notify": False,    # ... and a Windows notification
    "shutdown_delay": 60,     # seconds of warning before the computer shuts down (shutdown /s /f /t N)
    "construction_lines": False,  # Construction scanner: a gang announcement puts each highland on its own line
    "construction_taken": False,  # Construction scanner: highlands taken from other gangs are scanned too
    "construction_publish": False,  # Construction scanner window: a scan publishes when it ends (as a schedule does)
    "construction_highlands_first": False,  # Construction scanner: the report lists the highlands before the camps
    "construction_announcement": True,  # Construction scanner window: publish as a gang announcement,
    "construction_broadcast": False,  # as a broadcast,
    "construction_system": False,     # and as a system message
    "check_updates": True,    # look for a new release on GitHub when the app starts
    "skip_version": "",       # a release the player said no to: not offered again at start
    "update_channel": "master",  # where updates come from: "master" (stable releases) or "dev" (development builds)
    "log_level": "INFO",      # DEBUG | INFO | WARNING | ERROR: what the files in logs/ get
    "log_max_mb": 5,          # start a new log file after this many megabytes (0: never rotate)
    "log_backups": 5,         # old log files kept as name.1 ... name.N
}

# The portable character-settings file is intentionally narrower than a profile on disk.  A scan
# describes the particular character the game last showed us (skills, bag, pets and hotkeys), and
# the hearthstone home is learned from that character's travel.  Copying either to another
# character can make the bot act on facts that are not true there.
PROFILE_EXPORT_FORMAT = "unclefarmer-character-settings"
PROFILE_EXPORT_VERSION = 1
_PROFILE_ID_KEY = "_unclefarmer_character_identity"
# What tells a character's profile from the app's other JSON files (settings.json, a plan: they share a
# few key names with a profile, so one shared name proves nothing). A profile is saved with all its
# values, so every one the app wrote holds attack_keys and pk_mode (both are there since the first
# version), and an identified character's file holds its identity as well; settings.json and a plan
# hold none of the three. A test (test_character_import_refusals) keeps it so.
PROFILE_MARKS = (_PROFILE_ID_KEY, "attack_keys", "pk_mode")
# How many keys that only the app's settings have (or only a plan has: a profile has neither) make a
# file look like that one: a file without a mark that does is refused, and the refusal says so.
LOOK_ALIKE_KEYS = 2
# How many levels of objects and lists inside each other a file picked for an import may have. A
# profile nests a handful (a list of steps, each an object, with lists in it). A file nested a few
# hundred deep passes the reading on a shallow stack and is then written into the profile, which
# overflows Python's stack the next time it is copied, loaded or saved from the window's deeper one.
# So such a file is no character's and is refused when it is read: far above any real profile
# (a test keeps it so), far below what overflows.
MAX_NESTING = 64
# Also character-specific: the id of the daily schedule the Autopilot window made (it belongs to the
# character it was made for, and to this PC's schedules.json), the mark that its Autopilot day lost the
# plan it farms with (this PC's plans; engine/lost.py) and the identity inside the file (the
# destination's own, or none for an old name-only profile: a copy of the source's listed it twice).
CHARACTER_SPECIFIC_PROFILE_KEYS = frozenset(("scan", "hearth_home", "login_email",
                                             "gathering_areas", "gathering_refused",    # (engine/gathering.py)
                                             "autopilot_schedule", lostmark.DAY_KEY, _PROFILE_ID_KEY))

# One per character. Everything the bot needs to know about how YOU play.
LEVEL_KEEP_MOST = 2_000_000_000   # experience: the most "Stop before the next level" and keep_level take

GAME_SPEECH_MODES = ("running", "always", "never", "front")   # app "game_speech", and a profile's own


def game_speech_mode(app: dict[str, Any], profile: dict[str, Any] | None) -> str:
    """When the game's own speech is muted for this character: its own choice (Character settings,
    Overview), else the app's (File, Settings, Speech and language)."""
    own = (profile or {}).get("game_speech") or ""
    if own in GAME_SPEECH_MODES:
        return own
    general = app.get("game_speech", "running")
    return general if general in GAME_SPEECH_MODES else "running"


PROFILE_DEFAULTS: dict[str, Any] = {
    "game_speech": "",        # this character's own game_speech (GAME_SPEECH_MODES); "": as the app's
    "trigger_sequences": {},   # before/after ordered steps; absent stages keep legacy trigger ticks
    "keyboard_profiles": {},
    "move_keys": {"up": "w", "down": "s", "left": "a", "right": "d"},
    # Target keys pick the nearest target in one direction (the game's "turn" keys); the bot presses
    # the one pointing at the monster it chose, then checks the game selected that monster.
    "target_keys": {"west": "k", "north": "o", "south": "l", "east": ";"},
    "attack_keys": ["j", "y", ".", "h"],
    "keys_by_hand": [],       # the key settings (move_keys, sheet_key, attack_keys...) the player typed: a scan leaves them
    "attack_gap": 0.35,       # seconds between attack keys when the cast book can't confirm casts (old agent, smart skills off),
                              # and the wait (0.2 at least) when no skill is ready
    "attack_range": "auto",   # "auto": the base attack's range from the skill texts, less 2 (a number: fixed)
    "attack_style": "auto",   # "auto": melee classes walk to the enemy, ranged ones stand still; "follow"/"stationary"
    "pull_range": 0.0,        # tiles beyond our fighting reach to open fire on a monster that is closing in (0: from our reach)
    "end_safe": True,         # a run's end that falls back on a map without monsters (off: stays where it is)
    "fight_timeout": 45.0,
    "no_damage_timeout": 6.0,     # seconds a target may go without losing HP (a kill takes ~2-4 s)
    "no_damage_casts": 3,     # or this many of our own casts landing with no damage
    "press_burst": True,      # press a skill again and again until the game casts it (most casts per cooldown)
    "use_dodge_skills": False,  # Suppress and Vengeance right after a dodge (engine/dodges.py)
    "elf_plain_channels": False,  # Pyroblast and Blazing Storm cast as channels without Blazing Combo (Elf)
    "hp_potion": "auto",      # "auto": the strongest red potion on the hotkeys; or a potion's name
    "hp_key": "auto",         # old profiles: a key typed by hand; "auto" = the slot holding hp_potion
    "hp_below": "auto",       # percent, or "auto": as soon as one potion's worth is missing (engine/potions.py)
    "hp_cooldown": "auto",    # seconds, or "auto": the potion's own cooldown from the game's text
    "mp_use": True,           # MP comes from the character sheet
    "mp_potion": "auto",
    "mp_key": "auto",
    "mp_below": "auto",
    "mp_cooldown": "auto",
    "sheet_key": "",          # key that opens the character sheet (MP, bag load, fusion power); the scan fills it in
    "bag_full_at": 100,       # percent of the bag's load limit that counts as full (100: really full)
    "gear_throw": [],         # rarities of the equipment picked up while farming to throw away (engine/gearthrow.py)
    "gear_throw_minutes": 30,  # ... every this many minutes on the clock (a trip to town counts), and whenever the bag is full
    "gear_keep_bonus": True,  # ... but never a piece with a bonus ("plus:" in its details)
    "when_bag_full": "stop",  # after throwing what the rules say: "stop" go somewhere safe and stop; "unload" sell/store and come back; "nothing"
    "stop_on_drop_time": True,  # end the run when the day's drop time is down to drop_keep_minutes
    "drop_keep_minutes": 0,   # drop time to leave unused (minutes)
    "drop_tail_seconds": 300,  # drop time keeps running this long after we reach safety
    "stop_before_level": False,  # end the run when the next level needs less than level_keep_xp experience
    "level_keep_xp": 100000,  # ... that much experience still to go: the run stops before the level
    "skip_before_on_farm": True,  # a run that starts on its first farming map skips the Before farming list
    "autopilot_plan": "",       # Run, Autopilot: the plan the day farms with ("plan:<name>"; "" = the last one run)
    "autopilot_farm": "plan",   # ... farm with that plan, or "best": the best map for the level when it starts
    "autopilot_how": "lists",   # ... the Triggers lists around the farming, or "script": the script of the day
    "autopilot_start": "manual",  # ... only when Start is pressed, or "daily" at autopilot_time (Run, Schedules)
    "autopilot_time": "06:00",
    "autopilot_schedule": "",   # ... the id of the daily schedule the window made ("" = none)
    "gem_keep_arnebia": 20000,  # never spend arnebia below this: the tools (Gem Maker, Potion Maker, ...), the gang donation and fee, the supply restock's potions and the blacksmith; fares are not held back
    "bag_rules": {},          # the bag manager: item (lower case) -> {"action": keep|store|sell|throw, "keep": n}
    "only_this_run": False,   # items without a rule of the player's: touch only what this run picked up
                              # (off until the player ticks it)
    "discard_key": "shift+delete",  # the game's "discard item" key
    "sheet_every": 600,       # seconds between sheet readings by its key (bag load, drop time), sooner near a full bag; only
                              # when the agent can't ask for the sheet itself (agent 43, ask_sheet): then it is read every few seconds
    "vitals_key": "",         # the game's "own HP" key (W_SELF_HP, R): the server answers HP and MP, no window
    "points_key": "",         # the game's "accumulation points" key (W_SELF_LJ, T): rage, marks or
                              # combos, then fusion power and the pet's amiability
    "points_every": 1.5,      # seconds between those readings in fights, for classes whose skills spend them
    "mp_check_every": 10,     # seconds between MP readings with that key when MP is near the potion mark (30 otherwise); only
                              # when the agent can't ask for HP and MP itself (agent 39, check_mp)
    "close_popups": True,     # close windows the game opens on its own (team invites...) with Escape
    "end_with_hearthstone": False,  # to end on a map without monsters (_finish_safe only), go home with the hearthstone first
                                    # when one is at hand (off: walk there); every other ending ignores it
    # Character settings, Triggers (engine/triggers.py): Tools jobs run by themselves before a farming
    # run starts / after one finished. Every job has a tick per stage, the two independent.
    "sell_shards_before_farming": False,  # the game menu's Sell shards now, before a farming run starts
    "clean_bag_before_farming": False,    # the game menu's Clean the bag now, before a farming run starts
    "update_shard_prices_before_farming": False,   # the game menu's Update shard prices, before a farming run starts
    "gather_before_farming": False,       # Tools, Gathering (as set there), before a farming run starts
    "store_items_before_farming": False,  # the game menu's Store items now, before a farming run starts
    "restock_before_farming": False,      # the game menu's Restock now, before a farming run starts
    "sell_shards_after_farming": False,   # the game menu's Sell shards now, by itself after a farming run that finished
    "clean_bag_after_farming": False,     # the game menu's Clean the bag now, by itself after a farming run that finished
    "update_shard_prices_after_farming": False,    # the game menu's Update shard prices, after a farming run that finished
    "gather_after_farming": False,        # Tools, Gathering (as set there), after a farming run that finished
    "store_items_after_farming": False,   # the game menu's Store items now, after a farming run that finished
    "restock_after_farming": False,       # the game menu's Restock now, after a farming run that finished
    "lose_xp_before_farming": False,      # Tools, XP loser (as set there), before a farming run starts
    "lose_xp_after_farming": False,       # Tools, XP loser (as set there), after a farming run that finished
    "hearthstone_item": "Hearthstone",   # used from the bag; see bag keys below
    "hearthstone_key": "",    # or a hotkey instead of the bag (empty = use the bag)
    "bag_up": "up", "bag_down": "down", "bag_left": "left", "bag_right": "right",
    "use_key": "rctrl",       # uses the item under the cursor
    "category_key": "lctrl+alt+down",   # next category in a panel (the bag needs category 0)
    "panic_below": 30,        # percent: with stop_on_panic or flee_on_panic, act if HP stays under this...
    "stop_on_panic": False,   # stop the run when HP stays under panic_below (off: keep fighting; deaths are handled)
    "flee_on_panic": False,   # farming: hearthstone to town, heal, come back when HP stays under panic_below
    "say_player_attacks": False,  # say when a player (or their pet) strikes us (engine/players.py)
    "leave_on_player_attack": False,  # ... and, farming, go to town then as a lost fight does
    "respawn": "city",        # after dying: back to the city; "map" exists but isn't offered
    "use_resurrection_crystal": False,  # respawn with Resurrection Crystals (bag items: only if allowed)
    "stop_on_deaths": True,   # stop the run at the max_deaths-th death (off: farm on, however often)
    "max_deaths": 3,          # the run goes on after each death but the last: it stops at this one (0 also means never)
    "panic_after": 3.0,       # ...for this many seconds
    "stop_when_out_of_potions": True,  # the last red (or blue) potion is gone: end the run (restocked ones excepted)
    # ... and, farming outside a dungeon, practise in the secret room (no potions needed there) before ending it
    "practise_when_out_of_potions": False,
    "walk_diagonal": True,    # walk on the slant across open ground (both direction keys held at once)
    "follow_arrows": False,   # the game's follow key walked with the movement keys (engine/pfollow.py)
    "chase_range": 40,        # on a patrol loop: chase monsters at most this many walking steps away
    "boss_distance": 40,      # steps kept from a boss in sight (engine/bosses.py); 0: no keeping away
    "boss_leave": True,       # a boss that keeps coming back: leave the map for a while (engine/bosses.py)
    "boss_walk_offs": 3,      # ...after this many walk-offs from it within 5 minutes (0: at once)
    "boss_away_first": 60,    # seconds away the first time, doubled while the boss is still there...
    "boss_away_most": 300,    # ...up to this many seconds
    "boss_away_farm": True,   # fight on the way out and farm the map waited on (when its monsters are no stronger)
    "boss_notice_rooms": [],  # chat channels (4 team, 3 gang, 5 international, 0 global) told of each boss seen
    "boss_notice_text": "",   # the player's own boss notice (%boss%, %map%, %pos%); "": the bot's line, in English
    "boss_fight_keep": False,  # a character that fights from afar keeps boss_fight_steps from a boss it fights (engine/bossrange.py)
    "boss_fight_steps": 19,    # ...that many (5 to 30): the boss skills that hurt reach 15, a ranged attack 20
    "open_chests": True,      # farming: walk to a treasure chest that comes into sight and open it (engine/chests.py)
    "chest_under_attack": False,  # ... a chest next to us even while attacked, once ...
    "chest_attack_hp": 70,    # ... while our HP is at this percent or above
    "skip_demonized_elites": False,   # farming: never pick a "demonized" elite (not a boss) as a target
    "chest_hunt_minutes": 5,  # farming: our map's chest announced -> look for it this long (engine/chesthunt.py); 0: off
    "no_kill_minutes": 10,    # farming: no kill for this long -> another part of the map, the third time stop (engine/watchdog.py); 0: off
    "rest_below": 60,         # HP % under which we rest (drinking) before taking on the next monster
    "rest_until": 90,         # HP % a rest waits for
    # repair the gear when the game warns: "toolbox_smith" (a toolbox from the bag, else a city blacksmith),
    # "toolbox" (from the bag only) or "off"
    "repair_with": "toolbox_smith",
    "stop_when_gear_broken": True,  # gear broke and nothing can repair it: go somewhere safe and stop
    "stuck_limit": 6,         # stop after this many stuck walks in a row
    "fight_back": True,       # when hit while walking or travelling, fight back, then go on
    "nearest_monster": True,  # always fight the nearest monster (off: melee picks a calm one beside a pack)
    "fight_locked": False,    # fight monsters another player (or their pet) is already killing, while a hit can still land in time (off: leave the close calls too)
    "shoot_while_walking": False,  # every class: no pause in the walk after a cast (engine/freewalk); farming: a character that fights from afar shoots what comes into reach on its walk to a monster (dungeons have their own setting for this)
    "corpse_skill": False,    # farming: the learned Draw Blood, Skinning or Cut Flesh on our kills (engine/corpses.py)
    "corpse_keep_vitality": 0,  # ... until Vitality is down to this (0: until it runs out)
    "corpse_walk": True,      # ... walking up to corpses further off than the skill reaches from where we stand
    "corpse_all": False,      # ... and the other players' fresh corpses in sight too, not only our kills
    "corpse_retry": False,    # ... and a corpse once more when an attack cut its harvest
    "xp_cards": None,         # farming: keep a card of these strengths running, the strongest first ([]: none;
                              # None: not carried over from xp_card_name yet) (engine/xpcard.py)
    "xp_card_pause": False,   # ... and pause it while a farming run is away from the monsters
    "skills_by_slot": True,   # press attack skills through the game's own key method (agent 45), not the keyboard
    "menu_keys_retry": False,  # menus the game ignores: a moment before each choice, and once more with the keys
    "set_modes": True,        # before farming, set the game's PK mode below (off: the PK mode is left as it is)
    "pk_key": "b",            # cycles the PK mode
    "pk_mode": 1,             # PK_MODES index: pacifist mode with counterattack
    "target_mode_key": "v",   # cycles who the target key picks
    "target_mode": 2,         # TARGET_MODES index: enemies
    # Talking to NPCs (cable cars, airships, teleport circles). Inside a dialog the game moves the
    # cursor with the walking keys (W/S rows, A/D columns), Enter chooses, Esc closes.
    "enter_key": "enter",
    "esc_key": "esc",
    "prefer_walking": False,  # True: walk whenever the maps connect on foot (off: shortest way, cable cars and airships included)
    "use_transport": True,    # cable cars and teleport circles when travelling
    "speed_beast": "auto",    # fusion beast to travel on: "auto" the fastest Swift one, "none", or its name
    "fight_beast": "none",    # fusion beast to fight as: "none" (most players, for long farms), "auto", or its name
    # Farming inside a danger zone (engine/zonefarm), only when protected: the Poison Immunity talent
    # in the swamp, or fight_beast as a Fierce fusion beast.
    "hazard_farm": False,
    "hazard_exit_power": 10,  # leave the zone when fusion power drops to this (6 to 90)
    "hazard_back_power": 100,  # go back in once it is back to this (20 to 100, at least 10 above the leave line)
    "pets": [],               # pets in order, [{"name", "use"}]: the first ticked one that is ready comes out
    "pet_best": False,        # with none ticked, take out the highest pet (its level read from its description)
    # Talents (engine/talents.py): off until the player ticks it - every reset costs 200 arnebia a point.
    "farm_talents": False,    # put on farm_talent_list at a talent master before a run farms
    "farm_talent_list": [],   # talent names to have on while farming
    "talents_back": False,    # ... and usual_talent_list back when the run ends in a town with a talent master
    "usual_talent_list": [],
    # Medals (engine/medals.py): off until the player ticks it. Each medal by its id: [{"uid", "name"}].
    "farm_medals": False,     # wear farm_medal_list (and nothing else) before a run farms
    "farm_medal_list": [],
    "medals_back": False,     # ... and usual_medal_list again when the run ends, wherever it ends
    "usual_medal_list": [],
    "pet_hp_below": "auto",   # pet HP % under which a pet red potion is used ("auto": as soon as one potion's worth is missing)
    "pet_mp_below": "auto",   # the same for the pet's MP and a pet blue potion
    "pet_hp_cooldown": "auto",  # seconds between pet red potions at least ("auto": the potion's own cooldown)
    "pet_mp_cooldown": "auto",
    "pet_hp_key": "auto",     # "auto": the hotkey slot holding a Pet ... Red Potion, else the bag
    "pet_food": "Pet Rice Roll",  # fed when the pet's amiability is low (the game: "Increase 30% Amiability")
    "pet_food_below": 70,     # amiability under which the pet is fed (0: never)
    "pet_vitals_key": "",     # the game's pet HP key (W_PET_HP, Shift+R): the server answers the pet's HP and MP
    "pet_recall_at_end": False,  # put the pet away when a run finishes
    "pet_heal_with_skill": True,  # a class with a quick heal (Priest, Sorceress) heals the pet with it
    "pet_heal_below": 85,     # the pet's HP (%) under which it is healed with the skill
    "team_heal": True,        # while following, a class with a quick heal heals teammates with it
    # following (engine/followopts.py; a script's follow line may override each for one follow)
    "follow_role": "both",    # "both" help the fights and heal, "heal" heal only (never fight), "attack" never heal
    "follow_pull": False,     # also attack what comes within follow_pull_range tiles of the player...
    "follow_pull_range": 10,  # ...before anyone hits it
    "follow_help_team": True, # help with the team's fights (off: only what attacks us)
    "follow_distance": 3,     # tiles kept from the player (inside the heal's reach)
    "follow_skip": "",        # monster names never attacked while following, by commas
    "team_heal_below": 70,    # a teammate's HP (%) under which they are healed
    # Leading a team (Team tab; engine/teamlead.py). Everything off until the player ticks it.
    "team_hunt": False,
    "team_hunt_subscribe": False,
    "team_hunt_threshold": 0,
    "team_hunt_message": "",
    "team_hunt_return": False,
    "team_accept": False,     # take requests to join our team by ourselves
    "team_accept_who": "trusted",  # who may join: "trusted" (Private messages), "friends" (the game's), "list"
    "team_accept_list": [],   # names or ids for "list"
    "team_remove_offline": False,  # remove members who went offline (they don't answer the info key)
    "team_offline_every": 10,  # minutes between offline checks while farming
    "team_offline_town_only": False,  # check only when the run passes through a town
    "team_hand_over": False,  # hand the team over when the run ends...
    "team_hand_to": [],       # ...to the first of these names or ids who is in it
    "team_create": False,     # create the team when the run starts, if there is none
    "team_name": "",          # its name: letters and numbers
    "team_remake": False,     # a team of ours with another name is disbanded and made again
    "team_leave_others": False,  # leave a team another player leads when the run starts
    "team_stay_in_town": False,  # after the run, stay in town managing the team until stopped
    "smart_skills": True,     # pick skills from the game's own skill list and texts (off: cycle attack_keys)
    # The player's say over each skill on the keys, by name (engine/combat.py SKILL_USES):
    #   auto       the bot decides when (the default)
    #   never      never pressed
    #   emergency  only when HP is low (under emergency_below or defend_below)
    #   ready      pressed whenever it is ready in a fight, before the bot's own choice
    "skill_use": {},
    "skill_use_others": "auto",   # skills skill_use doesn't name (learned or put on a key later): auto or never
    "defend_below": 40,       # HP % under which the class's defensive skill is used
    "heal_with_skill": True,  # a class with its own quick heal (Healing Wave, Heal) heals with it
    "heal_below": 85,         # HP % under which that heal is cast, in fights and between them
    "heal_potion_below": 50,  # with that heal, red potions only under this HP %
    "skill_page_one": False,  # use only the skill keys of page 1: never turn to page 2, nothing put there
    "fill_empty_keys": True,  # put the heals, shields, buffs, dispels and items the bot uses on EMPTY keys
    "fill_empty_phrases": True,  # put useful quick phrase codes (/6 /5 /4, /7 for healers) on EMPTY phrase slots
    "teleport_key": "shift+p",   # the game's "teleport to the team leader" key (W_AMOVE): same map, 50 s cooldown
    "emergency_below": 50,    # HP % that (or a pack on us under 75%) calls for shields and big heals
    "use_buffs": True,        # keep the class's long buffs up; short ones at the start of hard fights
    "use_dispel": True,       # remove debuffs from ourselves with the class's dispel
    "use_combos": True,       # skill combos from the activated talents and the skill texts (engine/combos.py)
    "use_airships": True,     # airships too (they may cost Arnebia)
    "vip": False,             # VIPs ride cable cars and airships free (the menu's free entry)
    # a ride that costs arnebia also weighs its fare in walking steps (travel.FARE_STEPS): it is taken when it
    # saves a long walk, and still when there is no other way
    "save_fares": False,
    "use_travel_items": False, # teleport stones / hearthstone from the bag, on the bot's own: in the planned route,
                               # as the last way out of a stuck walk and out of a danger zone or Polson Wetland
                               # (travel.stones_allowed reads it, nobody else).
                               # Off: never, however stuck (the walk then stops the run and says why). What the
                               # player asks for by name needs no box: the end of a run on the hearthstone, "End the
                               # run with the hearthstone", the flight at low HP, a script's `hearthstone` and `use`,
                               # the `home` message
    "use_teleport_skills": True,  # a Mage's / Elf's teleport skill (mana only, no item): when it saves walking
    # An exit that twice in a trip led to another map than the map data says is written down and left out of
    # later plans for 14 days, unless there is no other way (travel.wrong_doors). Off: a trip's own judgement only.
    "remember_exits": False,
    "hearth_home": "",        # the square the hearthstone takes this character to (learned)
    "action_menu_key": "lctrl+enter",   # the game's Action menu (W_LOCAL_OPTION): has "leave" in instances
    # Restock: [{"item": "Large Red Potion", "min": 20, "stock": 200, "storage_first": true, "buy": true}]
    # A run starts by filling every item to its stock; while farming, a trip is made when one drops
    # below its min (and then everything short is topped up). Storehouse first (free), then the shop.
    "restock": [],
    "restock_check_every": 30,   # seconds between bag checks while farming
    "health_only_in_combat": False,  # True: ask for our HP/MP and the pet's at the start and in fights only (potions don't wait)
    "login_email": "",          # the saved Mist World account this character was last seen on
}

# The shape of each file, checked by Pydantic when it is read (see _read below). A value of the
# wrong type - a hand-edited file, or one an older version wrote differently - falls back to its
# default on its own; the rest of the file is kept, and a copy of it is kept aside. Unknown keys are kept, so the markers the
# app adds itself (_upgrade) and any key a newer version wrote are never lost. On many fields "auto"
# and a number mean the same, hence Auto.
Auto = str | float | int


class AppSettings(BaseModel):
    """settings.json."""
    model_config = ConfigDict(extra="allow")

    chat_filters: list[dict[str, Any]] = APP_DEFAULTS["chat_filters"]

    language: str = APP_DEFAULTS["language"]
    language_prompted: bool = APP_DEFAULTS["language_prompted"]
    game_folder: str = APP_DEFAULTS["game_folder"]
    speak: bool = APP_DEFAULTS["speak"]
    last_run: str = APP_DEFAULTS["last_run"]
    last_runs: dict[str, str] = APP_DEFAULTS["last_runs"]
    favorites: dict[str, str] = APP_DEFAULTS["favorites"]
    game_speech: str = APP_DEFAULTS["game_speech"]
    speech_no_cut: bool = APP_DEFAULTS["speech_no_cut"]
    fix_voice: bool = APP_DEFAULTS["fix_voice"]
    other_keys: bool = APP_DEFAULTS["other_keys"]
    results_speak: str = APP_DEFAULTS["results_speak"]
    results_every: int = APP_DEFAULTS["results_every"]
    daily_stop: bool = APP_DEFAULTS["daily_stop"]
    daily_stop_at: str = APP_DEFAULTS["daily_stop_at"]
    after_stop: str = APP_DEFAULTS["after_stop"]
    restart_lost_games: bool = APP_DEFAULTS["restart_lost_games"]
    login_own_games: bool = APP_DEFAULTS["login_own_games"]
    keep_awake: bool = APP_DEFAULTS["keep_awake"]
    pause_reminder: bool = APP_DEFAULTS["pause_reminder"]
    pause_reminder_minutes: int = APP_DEFAULTS["pause_reminder_minutes"]
    alarm_sound: bool = APP_DEFAULTS["alarm_sound"]
    alarm_notify: bool = APP_DEFAULTS["alarm_notify"]
    shutdown_delay: int = APP_DEFAULTS["shutdown_delay"]
    construction_lines: bool = APP_DEFAULTS["construction_lines"]
    construction_taken: bool = APP_DEFAULTS["construction_taken"]
    construction_publish: bool = APP_DEFAULTS["construction_publish"]
    construction_highlands_first: bool = APP_DEFAULTS["construction_highlands_first"]
    construction_announcement: bool = APP_DEFAULTS["construction_announcement"]
    construction_broadcast: bool = APP_DEFAULTS["construction_broadcast"]
    construction_system: bool = APP_DEFAULTS["construction_system"]
    check_updates: bool = APP_DEFAULTS["check_updates"]
    skip_version: str = APP_DEFAULTS["skip_version"]
    update_channel: Literal["master", "dev"] = APP_DEFAULTS["update_channel"]
    log_level: str = APP_DEFAULTS["log_level"]
    log_max_mb: int = APP_DEFAULTS["log_max_mb"]
    log_backups: int = APP_DEFAULTS["log_backups"]


class Profile(BaseModel):
    """profiles/<character>.json."""
    model_config = ConfigDict(extra="allow")
    game_speech: str = PROFILE_DEFAULTS["game_speech"]

    trigger_sequences: dict[str, Any] = PROFILE_DEFAULTS["trigger_sequences"]
    keyboard_profiles: dict[str, Any] = PROFILE_DEFAULTS["keyboard_profiles"]

    move_keys: dict[str, str] = PROFILE_DEFAULTS["move_keys"]
    target_keys: dict[str, str] = PROFILE_DEFAULTS["target_keys"]
    attack_keys: list[str] = PROFILE_DEFAULTS["attack_keys"]
    keys_by_hand: list[str] = PROFILE_DEFAULTS["keys_by_hand"]
    attack_gap: float = PROFILE_DEFAULTS["attack_gap"]
    attack_range: Auto = PROFILE_DEFAULTS["attack_range"]
    attack_style: str = PROFILE_DEFAULTS["attack_style"]
    pull_range: float = PROFILE_DEFAULTS["pull_range"]
    end_safe: bool = PROFILE_DEFAULTS["end_safe"]
    fight_timeout: float = PROFILE_DEFAULTS["fight_timeout"]
    no_damage_timeout: float | None = PROFILE_DEFAULTS["no_damage_timeout"]
    no_damage_casts: int = PROFILE_DEFAULTS["no_damage_casts"]
    press_burst: bool = PROFILE_DEFAULTS["press_burst"]
    use_dodge_skills: bool = PROFILE_DEFAULTS["use_dodge_skills"]
    elf_plain_channels: bool = PROFILE_DEFAULTS["elf_plain_channels"]
    hp_potion: str = PROFILE_DEFAULTS["hp_potion"]
    hp_key: str = PROFILE_DEFAULTS["hp_key"]
    hp_below: Auto | None = PROFILE_DEFAULTS["hp_below"]
    hp_cooldown: Auto | None = PROFILE_DEFAULTS["hp_cooldown"]
    mp_use: bool = PROFILE_DEFAULTS["mp_use"]
    mp_potion: str = PROFILE_DEFAULTS["mp_potion"]
    mp_key: str = PROFILE_DEFAULTS["mp_key"]
    mp_below: Auto | None = PROFILE_DEFAULTS["mp_below"]
    mp_cooldown: Auto | None = PROFILE_DEFAULTS["mp_cooldown"]
    sheet_key: str = PROFILE_DEFAULTS["sheet_key"]
    bag_full_at: int | None = PROFILE_DEFAULTS["bag_full_at"]
    when_bag_full: str = PROFILE_DEFAULTS["when_bag_full"]
    gear_throw: list[str] = PROFILE_DEFAULTS["gear_throw"]
    gear_throw_minutes: int = PROFILE_DEFAULTS["gear_throw_minutes"]
    gear_keep_bonus: bool = PROFILE_DEFAULTS["gear_keep_bonus"]
    stop_on_drop_time: bool = PROFILE_DEFAULTS["stop_on_drop_time"]
    drop_keep_minutes: int = PROFILE_DEFAULTS["drop_keep_minutes"]
    drop_tail_seconds: int = PROFILE_DEFAULTS["drop_tail_seconds"]
    stop_before_level: bool = PROFILE_DEFAULTS["stop_before_level"]
    level_keep_xp: int = PROFILE_DEFAULTS["level_keep_xp"]
    skip_before_on_farm: bool = PROFILE_DEFAULTS["skip_before_on_farm"]
    autopilot_plan: str = PROFILE_DEFAULTS["autopilot_plan"]
    autopilot_farm: str = PROFILE_DEFAULTS["autopilot_farm"]
    autopilot_how: str = PROFILE_DEFAULTS["autopilot_how"]
    autopilot_start: str = PROFILE_DEFAULTS["autopilot_start"]
    autopilot_time: str = PROFILE_DEFAULTS["autopilot_time"]
    autopilot_schedule: str = PROFILE_DEFAULTS["autopilot_schedule"]
    gem_keep_arnebia: int = PROFILE_DEFAULTS["gem_keep_arnebia"]
    bag_rules: dict[str, Any] = PROFILE_DEFAULTS["bag_rules"]
    only_this_run: bool = PROFILE_DEFAULTS["only_this_run"]
    discard_key: str = PROFILE_DEFAULTS["discard_key"]
    sheet_every: int | None = PROFILE_DEFAULTS["sheet_every"]
    vitals_key: str = PROFILE_DEFAULTS["vitals_key"]
    points_key: str = PROFILE_DEFAULTS["points_key"]
    points_every: float = PROFILE_DEFAULTS["points_every"]
    mp_check_every: int = PROFILE_DEFAULTS["mp_check_every"]
    close_popups: bool = PROFILE_DEFAULTS["close_popups"]
    end_with_hearthstone: bool = PROFILE_DEFAULTS["end_with_hearthstone"]
    sell_shards_before_farming: bool = PROFILE_DEFAULTS["sell_shards_before_farming"]
    clean_bag_before_farming: bool = PROFILE_DEFAULTS["clean_bag_before_farming"]
    update_shard_prices_before_farming: bool = PROFILE_DEFAULTS["update_shard_prices_before_farming"]
    gather_before_farming: bool = PROFILE_DEFAULTS["gather_before_farming"]
    store_items_before_farming: bool = PROFILE_DEFAULTS["store_items_before_farming"]
    restock_before_farming: bool = PROFILE_DEFAULTS["restock_before_farming"]
    sell_shards_after_farming: bool = PROFILE_DEFAULTS["sell_shards_after_farming"]
    clean_bag_after_farming: bool = PROFILE_DEFAULTS["clean_bag_after_farming"]
    update_shard_prices_after_farming: bool = PROFILE_DEFAULTS["update_shard_prices_after_farming"]
    gather_after_farming: bool = PROFILE_DEFAULTS["gather_after_farming"]
    store_items_after_farming: bool = PROFILE_DEFAULTS["store_items_after_farming"]
    restock_after_farming: bool = PROFILE_DEFAULTS["restock_after_farming"]
    lose_xp_before_farming: bool = PROFILE_DEFAULTS["lose_xp_before_farming"]
    lose_xp_after_farming: bool = PROFILE_DEFAULTS["lose_xp_after_farming"]
    hearthstone_item: str = PROFILE_DEFAULTS["hearthstone_item"]
    hearthstone_key: str = PROFILE_DEFAULTS["hearthstone_key"]
    bag_up: str = PROFILE_DEFAULTS["bag_up"]
    bag_down: str = PROFILE_DEFAULTS["bag_down"]
    bag_left: str = PROFILE_DEFAULTS["bag_left"]
    bag_right: str = PROFILE_DEFAULTS["bag_right"]
    use_key: str = PROFILE_DEFAULTS["use_key"]
    category_key: str = PROFILE_DEFAULTS["category_key"]
    panic_below: int = PROFILE_DEFAULTS["panic_below"]
    stop_on_panic: bool = PROFILE_DEFAULTS["stop_on_panic"]
    flee_on_panic: bool = PROFILE_DEFAULTS["flee_on_panic"]
    say_player_attacks: bool = PROFILE_DEFAULTS["say_player_attacks"]
    leave_on_player_attack: bool = PROFILE_DEFAULTS["leave_on_player_attack"]
    respawn: str = PROFILE_DEFAULTS["respawn"]
    use_resurrection_crystal: bool = PROFILE_DEFAULTS["use_resurrection_crystal"]
    stop_on_deaths: bool = PROFILE_DEFAULTS["stop_on_deaths"]
    max_deaths: int = PROFILE_DEFAULTS["max_deaths"]
    panic_after: float = PROFILE_DEFAULTS["panic_after"]
    stop_when_out_of_potions: bool = PROFILE_DEFAULTS["stop_when_out_of_potions"]
    practise_when_out_of_potions: bool = PROFILE_DEFAULTS["practise_when_out_of_potions"]
    walk_diagonal: bool = PROFILE_DEFAULTS["walk_diagonal"]
    follow_arrows: bool = PROFILE_DEFAULTS["follow_arrows"]
    chase_range: int = PROFILE_DEFAULTS["chase_range"]
    rest_below: int = PROFILE_DEFAULTS["rest_below"]
    rest_until: int = PROFILE_DEFAULTS["rest_until"]
    repair_with: str = PROFILE_DEFAULTS["repair_with"]
    stop_when_gear_broken: bool = PROFILE_DEFAULTS["stop_when_gear_broken"]
    stuck_limit: int = PROFILE_DEFAULTS["stuck_limit"]
    fight_back: bool = PROFILE_DEFAULTS["fight_back"]
    nearest_monster: bool = PROFILE_DEFAULTS["nearest_monster"]
    fight_locked: bool = PROFILE_DEFAULTS["fight_locked"]
    shoot_while_walking: bool = PROFILE_DEFAULTS["shoot_while_walking"]
    corpse_skill: bool = PROFILE_DEFAULTS["corpse_skill"]
    corpse_keep_vitality: float = PROFILE_DEFAULTS["corpse_keep_vitality"]
    corpse_walk: bool = PROFILE_DEFAULTS["corpse_walk"]
    corpse_all: bool = PROFILE_DEFAULTS["corpse_all"]
    corpse_retry: bool = PROFILE_DEFAULTS["corpse_retry"]
    xp_cards: list[float] | None = PROFILE_DEFAULTS["xp_cards"]
    xp_card_pause: bool = PROFILE_DEFAULTS["xp_card_pause"]
    open_chests: bool = PROFILE_DEFAULTS["open_chests"]
    chest_under_attack: bool = PROFILE_DEFAULTS["chest_under_attack"]
    chest_attack_hp: int = PROFILE_DEFAULTS["chest_attack_hp"]
    boss_leave: bool = PROFILE_DEFAULTS["boss_leave"]
    boss_walk_offs: int = PROFILE_DEFAULTS["boss_walk_offs"]
    boss_away_first: int = PROFILE_DEFAULTS["boss_away_first"]
    boss_away_most: int = PROFILE_DEFAULTS["boss_away_most"]
    boss_away_farm: bool = PROFILE_DEFAULTS["boss_away_farm"]
    boss_notice_rooms: list[int] = PROFILE_DEFAULTS["boss_notice_rooms"]
    boss_notice_text: str = PROFILE_DEFAULTS["boss_notice_text"]
    boss_fight_keep: bool = PROFILE_DEFAULTS["boss_fight_keep"]
    boss_fight_steps: int = PROFILE_DEFAULTS["boss_fight_steps"]
    skip_demonized_elites: bool = PROFILE_DEFAULTS["skip_demonized_elites"]
    skills_by_slot: bool = PROFILE_DEFAULTS["skills_by_slot"]
    menu_keys_retry: bool = PROFILE_DEFAULTS["menu_keys_retry"]
    set_modes: bool = PROFILE_DEFAULTS["set_modes"]
    pk_key: str = PROFILE_DEFAULTS["pk_key"]
    pk_mode: int = PROFILE_DEFAULTS["pk_mode"]
    target_mode_key: str = PROFILE_DEFAULTS["target_mode_key"]
    target_mode: int = PROFILE_DEFAULTS["target_mode"]
    enter_key: str = PROFILE_DEFAULTS["enter_key"]
    esc_key: str = PROFILE_DEFAULTS["esc_key"]
    prefer_walking: bool = PROFILE_DEFAULTS["prefer_walking"]
    use_transport: bool = PROFILE_DEFAULTS["use_transport"]
    speed_beast: str | bool = PROFILE_DEFAULTS["speed_beast"]
    fight_beast: str | bool = PROFILE_DEFAULTS["fight_beast"]
    hazard_farm: bool = PROFILE_DEFAULTS["hazard_farm"]
    hazard_exit_power: int = PROFILE_DEFAULTS["hazard_exit_power"]
    hazard_back_power: int = PROFILE_DEFAULTS["hazard_back_power"]
    pets: list[Any] = PROFILE_DEFAULTS["pets"]
    pet_best: bool = PROFILE_DEFAULTS["pet_best"]
    farm_talents: bool = PROFILE_DEFAULTS["farm_talents"]
    farm_talent_list: list[str] = PROFILE_DEFAULTS["farm_talent_list"]
    talents_back: bool = PROFILE_DEFAULTS["talents_back"]
    usual_talent_list: list[str] = PROFILE_DEFAULTS["usual_talent_list"]
    farm_medals: bool = PROFILE_DEFAULTS["farm_medals"]
    farm_medal_list: list[dict[str, Any]] = PROFILE_DEFAULTS["farm_medal_list"]
    medals_back: bool = PROFILE_DEFAULTS["medals_back"]
    usual_medal_list: list[dict[str, Any]] = PROFILE_DEFAULTS["usual_medal_list"]
    pet_hp_below: Auto | None = PROFILE_DEFAULTS["pet_hp_below"]
    pet_hp_cooldown: Auto | None = PROFILE_DEFAULTS["pet_hp_cooldown"]
    pet_hp_key: str = PROFILE_DEFAULTS["pet_hp_key"]
    pet_recall_at_end: bool = PROFILE_DEFAULTS["pet_recall_at_end"]
    pet_heal_with_skill: bool = PROFILE_DEFAULTS["pet_heal_with_skill"]
    pet_heal_below: Auto = PROFILE_DEFAULTS["pet_heal_below"]
    team_heal: bool = PROFILE_DEFAULTS["team_heal"]
    follow_role: str = PROFILE_DEFAULTS["follow_role"]
    follow_pull: bool = PROFILE_DEFAULTS["follow_pull"]
    follow_pull_range: int = PROFILE_DEFAULTS["follow_pull_range"]
    follow_help_team: bool = PROFILE_DEFAULTS["follow_help_team"]
    follow_distance: int = PROFILE_DEFAULTS["follow_distance"]
    follow_skip: str = PROFILE_DEFAULTS["follow_skip"]
    team_heal_below: Auto = PROFILE_DEFAULTS["team_heal_below"]
    team_accept: bool = PROFILE_DEFAULTS["team_accept"]
    team_accept_who: str = PROFILE_DEFAULTS["team_accept_who"]
    team_accept_list: list[str | int] = PROFILE_DEFAULTS["team_accept_list"]
    team_remove_offline: bool = PROFILE_DEFAULTS["team_remove_offline"]
    team_offline_every: int = PROFILE_DEFAULTS["team_offline_every"]
    team_offline_town_only: bool = PROFILE_DEFAULTS["team_offline_town_only"]
    team_hand_over: bool = PROFILE_DEFAULTS["team_hand_over"]
    team_hand_to: list[str | int] = PROFILE_DEFAULTS["team_hand_to"]
    team_create: bool = PROFILE_DEFAULTS["team_create"]
    team_name: str = PROFILE_DEFAULTS["team_name"]
    team_remake: bool = PROFILE_DEFAULTS["team_remake"]
    team_leave_others: bool = PROFILE_DEFAULTS["team_leave_others"]
    team_stay_in_town: bool = PROFILE_DEFAULTS["team_stay_in_town"]
    smart_skills: bool = PROFILE_DEFAULTS["smart_skills"]
    skill_use: dict[str, str] = PROFILE_DEFAULTS["skill_use"]
    skill_use_others: str = PROFILE_DEFAULTS["skill_use_others"]
    defend_below: int = PROFILE_DEFAULTS["defend_below"]
    heal_with_skill: bool = PROFILE_DEFAULTS["heal_with_skill"]
    heal_below: int = PROFILE_DEFAULTS["heal_below"]
    heal_potion_below: int = PROFILE_DEFAULTS["heal_potion_below"]
    fill_empty_keys: bool = PROFILE_DEFAULTS["fill_empty_keys"]
    skill_page_one: bool = PROFILE_DEFAULTS["skill_page_one"]
    fill_empty_phrases: bool = PROFILE_DEFAULTS["fill_empty_phrases"]
    teleport_key: str = PROFILE_DEFAULTS["teleport_key"]
    emergency_below: int = PROFILE_DEFAULTS["emergency_below"]
    use_buffs: bool = PROFILE_DEFAULTS["use_buffs"]
    use_dispel: bool = PROFILE_DEFAULTS["use_dispel"]
    use_combos: bool = PROFILE_DEFAULTS["use_combos"]
    use_airships: bool = PROFILE_DEFAULTS["use_airships"]
    vip: bool = PROFILE_DEFAULTS["vip"]
    save_fares: bool = PROFILE_DEFAULTS["save_fares"]
    use_travel_items: bool = PROFILE_DEFAULTS["use_travel_items"]
    use_teleport_skills: bool = PROFILE_DEFAULTS["use_teleport_skills"]
    remember_exits: bool = PROFILE_DEFAULTS["remember_exits"]
    hearth_home: str = PROFILE_DEFAULTS["hearth_home"]
    action_menu_key: str = PROFILE_DEFAULTS["action_menu_key"]
    restock: list[Any] = PROFILE_DEFAULTS["restock"]
    restock_check_every: int = PROFILE_DEFAULTS["restock_check_every"]
    health_only_in_combat: bool = PROFILE_DEFAULTS["health_only_in_combat"]
    login_email: str = PROFILE_DEFAULTS["login_email"]


# The game's own order (game.i.l(int) and k(int), read 2026-10-01). The bot reads the current value
# from the game and presses the key until it matches.
PK_MODES = ["pacifist mode", "pacifist mode with counterattack", "Moral Mode", "gang mode", "team mode",
            "all mode"]
TARGET_MODES = ["all", "own side", "enemies", "NPCs"]


_unreadable: set[str] = set()          # files that exist but could not be read: never overwrite them blindly
# Every read and write of settings.json and of the profiles: the window, a run's thread, the sound
# silencer and the scheduler all save them, and a save is a read of the file as it is now, the
# changes, and the write, all under this one lock.
_lock = threading.RLock()

# _load()'s answer about the file: read, not there, broken (kept aside, defaults), or there but
# unreadable right now (defaults that must never be saved over it)
OK, MISSING, CORRUPT, UNREADABLE = "ok", "missing", "corrupt", "unreadable"
_UNREADABLE_READ = "can't read %s right now, so what it holds is not known - close whatever holds it and try again"
_UNREADABLE_SAVE = "can't read %s, so nothing was saved over it - close whatever holds it and try again"


class Saved(dict[str, Any]):
    """Settings or a profile as read from the file. It remembers what was read (base), so a save
    writes only the values its holder changed onto what the file holds by then: a run's profile
    taken at its start, or the window's settings, can no longer put back a value somebody else
    saved meanwhile (the player's edit while the bot ran, the sound list saved by the silencer)."""

    def __init__(self, data: Mapping[str, Any]) -> None:
        super().__init__(data)
        self.base: dict[str, Any] = copy.deepcopy(dict(data))
        self.held_back: dict[str, Any] = {}      # what set_for_now() hides: see _write
        self.active: set[str] = set()            # the keys it has set for now


def working_copy(p: Mapping[str, Any]) -> dict[str, Any]:
    """A copy of p to change and save, that still remembers what the file held when p was read: saving
    it writes only what was changed in it (see Saved), where dict(p) would write every value it was
    read with, over whatever was saved meanwhile."""
    if not isinstance(p, Saved):
        return dict(p)
    mine = Saved(p)
    mine.base = copy.deepcopy(p.base)
    mine.held_back = copy.deepcopy(p.held_back)
    mine.active = set(p.active)
    return mine


def set_not_saved(p: dict[str, Any], key: str, value: Any) -> None:
    """Set a value that a later save of p leaves alone: a run's own override (an old agent's keys
    off for this run), or a value already saved another way (update_app)."""
    p[key] = value
    if isinstance(p, Saved):
        p.base[key] = copy.deepcopy(value)


def set_for_now(p: dict[str, Any], values: Mapping[str, Any]) -> Callable[[], None]:
    """Set values no save of p writes, until the returned function puts back what was there. p stays
    the same object, so what a run learns and saves meanwhile is written alone and kept after."""
    base = p.base if isinstance(p, Saved) else {}
    before = [(k, k in p, p.get(k), k in base, copy.deepcopy(base.get(k))) for k in values]
    mine: set[str] = set()          # the keys this call is the first to set (set twice: the first holds)
    for key, value in values.items():
        if isinstance(p, Saved) and key not in p.active:
            mine.add(key)
            p.active.add(key)
            if key in p:
                p.held_back[key] = copy.deepcopy(p[key])
        set_not_saved(p, key, value)

    def back() -> None:
        for key, had, value, had_base, base_value in before:
            if had:
                p[key] = value
            else:
                p.pop(key, None)
            if isinstance(p, Saved):
                if key in mine:
                    p.held_back.pop(key, None)
                    p.active.discard(key)
                if had_base:
                    p.base[key] = base_value
                else:
                    p.base.pop(key, None)
    return back


def _changes(data: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]] | None:
    """(values the holder set, keys it removed) since it read data; None for a plain dict, which
    is a whole new set of values (an import, the first start's choices)."""
    base = data.base if isinstance(data, Saved) else None
    if base is None:
        return None
    changed = {k: copy.deepcopy(v) for k, v in data.items() if k not in base or base[k] != v}
    return changed, [k for k in base if k not in data]


def unsaved_changes(p: Mapping[str, Any]) -> dict[str, tuple[Any, Any]]:
    """{key: (as read, as it is now)} for the values p's holder changed since it was read, the ones
    a save would write (see Saved)."""
    changes = _changes(p)
    if changes is None:
        return {}
    base = cast(Saved, p).base
    return {key: (copy.deepcopy(base.get(key)), value) for key, value in changes[0].items()}


def _aside_name(path: str) -> str:
    return json.aside_name(path)


def _keep_aside(path: str) -> bool:
    """Move a file we could not read to <name>.corrupt, when the file system lets us."""
    try:
        filelock.move(path, _aside_name(path))
        return True
    except OSError:
        return False


def _copy_aside(path: str) -> None:
    """A copy of a file with values we could not use, as <name>.corrupt; the file itself stays."""
    try:
        shutil.copyfile(path, _aside_name(path))
    except OSError:
        pass


def _load(path: str, defaults: dict[str, Any], model: type[BaseModel]) -> tuple[dict[str, Any], str]:
    """(the file's values, OK) - or the defaults and why (MISSING, CORRUPT, UNREADABLE).

    Only broken JSON is kept aside as <name>.corrupt. A file that is there but can't be read (a
    Windows sharing violation that outlasts jsonio's short wait, no permission) is left exactly as
    it is: it once went to .corrupt as if broken, and the defaults were saved in its place."""
    try:
        # utf-8-sig: a file saved by Notepad starts with a byte order mark, which the JSON
        # reader takes for broken JSON - the player's settings went to .corrupt and defaults
        raw = json.read(path)
        if not json.is_object(raw):
            raise ValueError("not a JSON object")
    except FileNotFoundError:
        _unreadable.discard(path)
        return copy.deepcopy(defaults), MISSING
    except ValueError:
        # Broken: the defaults are used, and the next save writes over the player's file. Keep
        # the broken one aside so nothing is lost for good (a copy, if it can't be moved).
        if not _keep_aside(path):
            _copy_aside(path)
        _unreadable.discard(path)
        return copy.deepcopy(defaults), CORRUPT
    except OSError as e:
        # There but unreadable right now: defaults for this reading only, and no save goes over
        # the file until it has been read again (_write).
        _unreadable.add(path)
        applog.write("couldn't read %s, so it is left as it is: %s" % (path, e), "WARNING")
        return copy.deepcopy(defaults), UNREADABLE
    # Pydantic checks the shape; the defaults fill whatever the file doesn't carry.
    merged = {**copy.deepcopy(defaults), **raw}
    try:
        data = model.model_validate(merged).model_dump()
    except ValidationError as e:
        # One value of the wrong type cost the player the whole profile (live 2026-10-22: two
        # pet settings typed as numbers held "auto", so every profile fell back to the
        # defaults). Only those values go back to their defaults; a copy keeps the originals.
        _copy_aside(path)
        for err in e.errors():
            if err["loc"]:
                key = str(err["loc"][0])          # a top-level field name
                merged[key] = copy.deepcopy(defaults[key]) if key in defaults else None
        data = model.model_validate(merged).model_dump()
    _unreadable.discard(path)
    return data, OK


def _write(path: str, data: Mapping[str, Any], current: Callable[[], tuple[dict[str, Any], str]],
           extra: Mapping[str, Any] | None = None) -> None:
    """Save data to path. current() reads what the file holds now (as _load does).

    A Saved puts only what its holder changed onto that; a plain dict is written whole. Either way
    nothing is written while the file is there but unreadable: the holder may only have the
    defaults, and the player's real values would be lost under them. When the file is gone or
    broken by now, the holder's whole values are the best there is and are written whole."""
    with _lock:
        now, how = current()
        if how == UNREADABLE:
            raise OSError(_UNREADABLE_SAVE % path)
        changes = _changes(data)
        out: dict[str, Any]
        if changes is None or how != OK:
            out = copy.deepcopy(dict(data))
            if isinstance(data, Saved):
                out.update(copy.deepcopy(data.held_back))
        else:
            changed, removed = changes
            out = {k: v for k, v in now.items() if k not in removed}
            out.update(changed)
        out.update(extra or {})
        json.save(path, out, indent=2)
        if isinstance(data, Saved):
            data.base = copy.deepcopy(dict(data))      # saved: from now on its changes are counted from here


def _app_defaults() -> dict[str, Any]:
    # An existing installation predates the first-launch prompt: keep its preferences.
    return {**APP_DEFAULTS, "language_prompted": os.path.exists(paths.SETTINGS)}


def _load_app() -> tuple[dict[str, Any], str]:
    return _load(paths.SETTINGS, _app_defaults(), AppSettings)


def load_app() -> dict[str, Any]:
    with _lock:
        return Saved(_load_app()[0])


def load_app_strict() -> dict[str, Any]:
    """load_app, but OSError when settings.json is there and can't be read right now: load_app then
    hands back the defaults, which a reader that acts on a saved list must not take for the
    player's own values."""
    with _lock:
        data, how = _load_app()
        if how == UNREADABLE:
            raise OSError(_UNREADABLE_READ % paths.SETTINGS)
        return Saved(data)


def save_app(data: dict[str, Any]) -> None:
    """Save the app settings: a dict from load_app() saves only the values changed since it was read
    (or last saved), onto what the file holds now - see Saved."""
    _write(paths.SETTINGS, data, _load_app)


def update_app(changes: Mapping[str, Any]) -> dict[str, Any]:
    """Set these settings and only these, on settings.json as it is now, under the settings lock -
    for a writer that holds no settings of its own (the sound silencer on its thread, a dialog that
    changes one list). Returns the settings as saved. OSError when the file can't be read or
    written; nothing is changed then."""
    with _lock:
        now, how = _load_app()
        if how == UNREADABLE:
            raise OSError(_UNREADABLE_SAVE % paths.SETTINGS)
        now.update(copy.deepcopy(dict(changes)))
        json.save(paths.SETTINGS, now, indent=2)
        return Saved(now)


_PROFILE_ID_SEPARATOR = "\x1f"
# What the bot learns lives next to the profiles (entrances, weights, teleports, landings, guards,
# level tops): never a character, so never in the list of profiles.
LEARNED_PREFIX = "_learned_"
PRIVATE_PREFIX = "_"          # every file of the bot's own in the profiles folder (a character's never starts so)


def character_profile(name: str, entity_id: object, server: str = "") -> str:
    """An internal, per-character profile key from a game reading.

    Names are not unique: the same player name can exist on more than one server.  The game gives
    every logged-in character an entity id, which distinguishes those characters without making a
    network address part of the player's settings.  Keep the separator out of the visible name so
    callers can still pass a legacy, name-only profile unchanged.
    """
    if not name or entity_id in (None, ""):
        return name
    return name + _PROFILE_ID_SEPARATOR + server + _PROFILE_ID_SEPARATOR + str(entity_id) if server \
        else name + _PROFILE_ID_SEPARATOR + str(entity_id)


def live_profile(name: str, entity_id: object, server: str = "") -> str:
    """The profile key of a character read live from the game.

    The server comes from the game's route (link.server_name); when it can't be read (a port the
    bot doesn't know, an agent that doesn't answer), the key used to name only the character's id
    and the bot started from the defaults beside a complete Name--S1--<id>.json (a profiles folder
    copied to another PC).  So when exactly one profile with a server holds this name and id, it
    is this character's; with none, or one per server, the id-only key stays (it can't tell them
    apart).
    """
    key = character_profile(name, entity_id, server)
    if server or not is_character_profile(key):
        return key
    labelled = _server_profiles(name, str(entity_id))
    return labelled[0] if len(labelled) == 1 else key


def run_key(given: str | None, observed: str) -> str:
    """The profile key a run files its character under: the key the run was given when it names a
    server and the same character the game shows, else the key read live from the game (observed:
    live_profile). A name-only or id-only key the window gave is replaced by the live one, so what
    the run learns is kept under one key. The walking window's route is planned under the same key."""
    if given and same_character(given, observed) and profile_server(given):
        return given
    return observed


def _server_profiles(name: str, entity_id: str) -> list[str]:
    """The profile keys with a server saved for this name and id (Name--<server>--<id>.json)."""
    pattern = glob.escape(paths.safe_name(name)) + "--*--" + glob.escape(paths.safe_name(entity_id)) + ".json"
    found: list[str] = []
    for path in glob.glob(os.path.join(glob.escape(paths.PROFILES), pattern)):
        try:
            data: object = json.read(path)          # (utf-8-sig: a profile saved with Notepad starts with a byte order mark)
        except (OSError, ValueError):
            continue
        identity: object = data.get(_PROFILE_ID_KEY) if json.is_object(data) else None
        if not isinstance(identity, str):
            continue
        got_name, got_server, got_id = _profile_parts(identity)
        if got_server and got_name == name and got_id == entity_id and identity not in found:
            found.append(identity)
    return found


def profile_display(character: str) -> str:
    """The unambiguous, screen-reader-friendly label for a profile key."""
    name, server, entity_id = _profile_parts(character)
    if server:
        return _("{name} - {server}", name=name, server=server)
    return _("{name} - character {id}", name=name, id=entity_id) if entity_id else name


def _profile_parts(character: str) -> tuple[str, str | None, str | None]:
    name, separator, rest = character.partition(_PROFILE_ID_SEPARATOR)
    if not separator:
        return name, None, None
    server, separator, entity_id = rest.partition(_PROFILE_ID_SEPARATOR)
    return (name, server, entity_id) if separator else (name, None, server)


def same_character(first: str, second: str) -> bool:
    """Whether two profile keys name the same game character.

    An old, ID-only key can still match either server while it is being upgraded.  Once both keys
    name a server, though, the server is part of the identity: entity IDs are not known to be
    global across Mist World's servers.
    """
    first_name, first_server, first_id = _profile_parts(first)
    second_name, second_server, second_id = _profile_parts(second)
    return bool(first_id and first_name == second_name and first_id == second_id
                and (not first_server or not second_server or first_server == second_server))


def is_character_profile(character: str) -> bool:
    return _profile_parts(character)[2] is not None


def profile_server(character: str) -> str:
    """The known player-facing server label, or empty while only the entity ID is available."""
    return _profile_parts(character)[1] or ""


def profile_name(character: str | None) -> str:
    """The character's name as the game and the player write it, from a profile key or a name."""
    return _profile_parts(character or "")[0]


def profile_id(character: str | None) -> str | None:
    """The game's id for the character in a profile key; None for a name-only key."""
    return _profile_parts(character or "")[2]


def stable_key(character: str | None) -> str:
    """The durable key for character-scoped application state.

    Keep every confirmed part of the live identity.  In particular, S1 and S2 must not share a
    last-run choice merely because their character IDs happen to agree.  An ID-only key remains
    the best available fallback for an older agent that cannot report its server.
    """
    name, server, entity_id = _profile_parts(character or "")
    return character_profile(name, entity_id, server or "") if entity_id else name


def is_profile_of(game: str | None, profile: str | None) -> bool:
    """Whether a game's profile key is this profile's character. A name-only (old) profile still
    matches its name, as it did before characters had their own keys."""
    if not game or not profile:
        return False
    if game == profile or same_character(game, profile):
        return True
    return not is_character_profile(profile) and profile_name(game) == profile


def last_run_of(app: dict[str, Any], character: str | None) -> str | None:
    """What a character ran last ("plan:name"), without borrowing another server's state.

    Older name-only and ID-only entries are adopted as a one-way compatibility fallback.  They
    stop being safe to adopt as soon as a different confirmed server identity with the same name
    and ID has its own entry.
    """
    if not character:
        return None
    runs: dict[str, str] = app.get("last_runs") or {}
    key = stable_key(character)
    if key in runs:
        return runs[key]
    name, _server, entity_id = _profile_parts(character)
    if entity_id:
        other_server = any(profile_name(candidate) == name and profile_id(candidate) == entity_id
                           and profile_server(candidate) and candidate != key for candidate in runs)
        if not other_server:
            legacy = character_profile(name, entity_id)
            if legacy in runs:
                return runs[legacy]
    other_character = any(profile_name(candidate) == name and profile_id(candidate)
                          and candidate != key for candidate in runs)
    return None if other_character else runs.get(name)


def remember_character_account(character: str, email: str) -> bool:
    """Record the saved account a live character belongs to, returning whether it changed."""
    key = stable_key(character)
    if not is_character_profile(key):
        raise ValueError("the character has no game id")
    profile = load_profile(key)
    changed = profile.get("login_email") != email
    if changed:
        profile["login_email"] = email
        save_profile(key, profile)
    return changed


def automatic_login_profiles() -> list[tuple[str, str]]:
    """Identified profiles with a saved account learned from a live connected character."""
    choices: list[tuple[str, str]] = []
    for character in profiles():
        email = load_profile(character).get("login_email")
        if is_character_profile(character) and isinstance(email, str) and email:
            choices.append((character, email))
    return sorted(choices, key=lambda choice: profile_display(choice[0]).casefold())


def profile_path(character: str) -> str:
    name, server, entity_id = _profile_parts(character)
    stem = paths.safe_name(name)
    if entity_id:
        if server:
            stem += "--" + paths.safe_name(server)
        stem += "--" + paths.safe_name(entity_id)
    return os.path.join(paths.PROFILES, stem + ".json")


def profiles(strict: bool = False) -> list[str]:
    """Known profile keys, including the identity stored by newer profile files.

    Old name-only files remain selectable.  A newer file carries its key inside the JSON because
    filenames are deliberately safe and cannot retain the private separator used by the key.

    strict: OSError when a character's file is there but can't be read right now (else it is listed
    by its file name), for a reader that must know every character.
    """
    found: list[str] = []
    for filename in os.listdir(paths.PROFILES):
        if not filename.endswith(".json") or filename.startswith(LEARNED_PREFIX):
            continue                  # (the _learned_*.json files are what the bot learned, not characters)
        path = os.path.join(paths.PROFILES, filename)
        data: object = None
        try:
            data = json.read(path)          # (utf-8-sig: a profile saved with Notepad starts with a byte order mark)
            identity: object = data.get(_PROFILE_ID_KEY) if json.is_object(data) else None
        except (OSError, ValueError) as e:
            identity = None
            # (of the bot's own "_" files, only one named like a character's counts: "--<id>.json")
            if strict and isinstance(e, OSError) and not isinstance(e, FileNotFoundError) and (
                    not filename.startswith(PRIVATE_PREFIX) or re.search(r"--\d+\.json$", filename)):
                raise
        if filename.startswith(PRIVATE_PREFIX) and not _a_profile(data):
            # the bot's own files beside the profiles (the interrupted runs, the game restarts, the
            # day's chain and purchases): "_game_restarts" showed among the characters to copy from.
            # A character's name with a sign first ("*Ace" -> "_Ace.json") is still a profile.
            continue
        found.append(identity if isinstance(identity, str) and identity else filename[:-5])
    return sorted(found, key=lambda value: profile_display(value).casefold())


def _a_profile(data: object) -> bool:
    """A file's JSON is a character's profile: it holds one of the PROFILE_MARKS."""
    return json.is_object(data) and any(mark in data for mark in PROFILE_MARKS)


def _load_profile(character: str) -> tuple[dict[str, Any], str]:
    """The character's profile as its file holds it now, upgraded, and how it read (see _load)."""
    path = profile_path(character)
    # On first use of an identified character, retain its old name-only choices.  The first save
    # writes a separate file, so the two same-name characters become independent without deleting
    # or changing the legacy file.
    name, server, entity_id = _profile_parts(character)
    source = path
    if entity_id and not os.path.exists(path):
        identified = profile_path(character_profile(name, entity_id)) if server else None
        legacy = profile_path(name)
        if identified and os.path.exists(identified):
            source = identified
        elif os.path.exists(legacy):
            source = legacy
    data, how = _load(source, PROFILE_DEFAULTS, Profile)
    return _upgrade(data), how


def load_profile(character: str) -> dict[str, Any]:
    """The character's profile; a new one from the defaults if there is none yet. Saving it writes
    only what was changed in it since (see Saved)."""
    with _lock:
        return Saved(_load_profile(character)[0])


def load_profile_strict(character: str) -> dict[str, Any]:
    """load_profile, but OSError when the character's file is there and can't be read right now:
    load_profile then hands back the defaults, which a reader that acts on a saved choice must not
    take for the player's own (load_app_strict, for a profile)."""
    with _lock:
        data, how = _load_profile(character)
        if how == UNREADABLE:
            raise OSError(_UNREADABLE_READ % profile_path(character))
        return Saved(data)


class SavedProfile:
    """A character's settings as last saved, for a reader that looks at them every few seconds: read
    again only when their file changed."""

    def __init__(self) -> None:
        self._at: tuple[str, int] | None = None      # (whose, the time of the file) as last read
        self._profile: dict[str, Any] = {}

    def read(self, character: str) -> dict[str, Any] | None:
        """The settings (empty: this character has none saved yet). While the file can't be read, as
        they were at the last look; None when there was none, and nothing is known then."""
        try:
            try:
                time = os.stat(profile_path(character)).st_mtime_ns
            except FileNotFoundError:
                time = 0                # none of its own yet (a new character, or an older file name)
            if self._at != (character, time):
                profile = load_profile_strict(character) if time or has_profile(character) else {}
                self._at, self._profile = (character, time), profile
        except OSError:
            if self._at is None or self._at[0] != character:
                return None
        return self._profile


def _upgrade_xp_card(p: dict[str, Any]) -> None:
    """2026-11-12: the on/off "xp_card" (it used the strongest card in the bag) became the card the
    player chooses (xp_card_name). The old tick named no card, so it carries no choice over."""
    p.pop("xp_card", None)


def _upgrade_xp_cards(p: dict[str, Any]) -> None:
    """2026-11-17: one chosen card (xp_card_name) became ticks for several kinds (xp_cards). The
    chosen kind is the one ticked. A profile that never saved its ticks keeps its old name in the
    file, so this runs again on each read until it does, and gives the same ticks each time."""
    name = p.pop("xp_card_name", "")
    if p.get("xp_cards") is None:
        from .engine.xpcard import strength
        s = strength(name) if isinstance(name, str) else None
        p["xp_cards"] = [s] if s else []


# Keys the bot presses whenever it needs them: an empty one would press nothing (or fail) in the middle of a run.
ALWAYS_PRESSED_KEYS = ("enter_key", "esc_key", "discard_key", "action_menu_key", "teleport_key")


def _upgrade_empty_keys(p: dict[str, Any]) -> None:
    """A key the bot always presses that was saved or imported empty (or not text) goes back to its default."""
    for key in ALWAYS_PRESSED_KEYS:
        v = p.get(key)
        if not isinstance(v, str) or not v.strip():
            p[key] = PROFILE_DEFAULTS[key]


def _upgrade(p: dict[str, Any]) -> dict[str, Any]:
    """A profile saved by an older version, brought up to date: each step below once, in order."""
    for step in UPGRADES:
        step(p)
    return p


def _upgrade_choices(p: dict[str, Any]) -> None:
    """Profiles saved before 2026-10-04's choices: on/off beasts, a single pet name, shard lists."""
    shards: list[str] | None = p.pop("sell_shards", None)
    if shards:
        rules: dict[str, Any] = p.setdefault("bag_rules", {})
        for n in shards:
            rules.setdefault(n.lower(), {"action": "sell", "keep": 0})
    for k in ("sell_shards_on_trip", "sell_loot", "store_loot"):
        p.pop(k, None)
    if isinstance(p.get("fight_beast"), bool):
        p["fight_beast"] = "auto" if p["fight_beast"] else "none"
    if p.pop("fusion_beasts", True) is False:
        p["speed_beast"] = "none"
    old = p.pop("pet", None)
    if old and not p.get("pets"):
        p["pets"] = [] if old == "auto" else [{"name": old, "use": True}]
        p["pets_any"] = old == "auto"
    for k in ("hp_key", "mp_key"):
        if p.get(k) in ("num1", "num2"):      # the old default pressed the keypad, which does nothing
            p[k] = "auto"


def _upgrade_shard_lists(p: dict[str, Any]) -> None:
    """2026-10-06: the player sorts shards into throw / keep / sell lists. Before, a shard with no
    rule was thrown when the Shard Market paid under 1000. A profile saved before gets that as its
    lists once, so nothing changes until the player moves a shard; a new profile starts with all
    kept. The "Make into gems" list went out of the bag (gem making is the Gem Maker's job): shards
    that were in it stay in the bag."""
    if not p.get("shard_lists"):
        if p.get("potions_auto"):
            from .engine.town import shard_catalog
            known: dict[str, Any] = p.setdefault("bag_rules", {})
            for n, v in shard_catalog()[0].items():
                if n.lower() not in known and (v.get("price") or 0) < 1000:
                    known[n.lower()] = {"action": "throw", "keep": 0}
        p["shard_lists"] = True
    bag_rules: dict[str, dict[str, Any]] = p.get("bag_rules") or {}
    for name, r in list(bag_rules.items()):
        if r.get("action") == "gem":
            del p["bag_rules"][name]


def _upgrade_potions(p: dict[str, Any]) -> None:
    """Potions before 2026-10-04 evening: fixed 80% / 3 s, MP off at 0. The bot now works the mark
    and cooldown out from the potion itself; old defaults become "auto" once (marker saved with
    the profile), numbers a player changed stay as they are."""
    if p.get("potions_auto"):
        return
    if p.get("hp_below") == 80:
        p["hp_below"] = "auto"
    if p.get("mp_below") in (0, 40, None):
        p["mp_below"] = "auto"
    for k in ("hp_cooldown", "mp_cooldown"):
        if p.get(k) == 3.0:
            p[k] = "auto"
    p["mp_use"] = True
    p.pop("mp_checked", None)
    p["potions_auto"] = True


def _upgrade_pet_potions(p: dict[str, Any]) -> None:
    """Pet potions before 2026-10-21: red only, at a fixed 50% with 10 s between. Pets died with
    potions in the bag; the marks now work like our own. A number the player chose stays."""
    if p.get("pet_potions_auto"):
        return
    if p.get("pet_hp_below") in (50, None):
        p["pet_hp_below"] = "auto"
    if p.get("pet_hp_cooldown") in (10, 10.0, None):
        p["pet_hp_cooldown"] = "auto"
    p["pet_potions_auto"] = True


def _upgrade_once(marker: str, key: str, old: Collection[object], new: object) -> Callable[[dict[str, Any]], None]:
    """A default that changed: the old one becomes the new once (the marker is saved with the
    profile); a number the player chose stays."""
    def step(p: dict[str, Any]) -> None:
        if not p.get(marker):
            if p.get(key) in old:
                p[key] = new
            p[marker] = True
    return step


def _upgrade_dropped(p: dict[str, Any]) -> None:
    """Pulling back from a pack is gone: the monsters followed at our own speed and kept hitting a
    character that had stopped attacking, so every pull-back cost potions and most ended in death."""
    for k in ("retreat", "retreat_below", "retreat_pack", "retreats_warn"):
        p.pop(k, None)


def _upgrade_low_hp(p: dict[str, Any]) -> None:
    """2026-11-18: "When HP stays low" acts at 30% for 3 s (it was 25% for 10 s, and with fleeing
    added, 10 s under a quarter of the HP was often a death). A profile keeps every value it was
    saved with, so the old default stayed in it for good: changed once, both together, and only
    when neither number was the player's own."""
    if p.get("low_hp_defaults"):
        return
    if p.get("panic_below") in (25, None) and p.get("panic_after") in (10, 10.0, None):
        p["panic_below"], p["panic_after"] = 30, 3.0
    p["low_hp_defaults"] = True


def _upgrade_class_reach(p: dict[str, Any]) -> None:
    """Every class fights from its own base attack's distance (Bot.reach, "auto"): a range typed in
    by hand before that became the rule goes back to auto, once. One set after this is kept."""
    if not p.get("class_reach"):
        p["attack_range"] = "auto"
        p["class_reach"] = True


def _fill_empty_numbers(p: dict[str, Any]) -> None:
    """A number the player emptied by hand in the file (null) is the default again: the windows and the
    fight, the sheet and the bag reads all take these as numbers (the model lets null through for the
    older profiles the steps above bring up to date)."""
    for key in ("no_damage_timeout", "sheet_every", "bag_full_at"):
        if p.get(key) is None:
            p[key] = copy.deepcopy(PROFILE_DEFAULTS[key])


UPGRADES: list[Callable[[dict[str, Any]], None]] = [
    _upgrade_choices, _upgrade_shard_lists, _upgrade_potions, _upgrade_pet_potions,
    # Before 2026-10-04 night the sheet was the only way to read MP and opened every minute (every
    # 15 s near the potion mark). MP now comes from the own-HP key; the sheet is for load and drop time.
    _upgrade_once("sheet_quiet", "sheet_every", (60, None), 600),
    # Before 2026-10-07 a target could go 15 s without losing HP before we left it; a whole kill
    # takes 2-4 s, so that was standing still for several kills' time.
    _upgrade_once("no_damage_quick", "no_damage_timeout", (15, 15.0, None), 6.0),
    # Before 2026-10-08 the bag counted as full at 90% of its load: a run went home with a tenth
    # of the bag still free. Full now means full.
    _upgrade_once("bag_really_full", "bag_full_at", (90, None), 100),
    _upgrade_dropped,
    _upgrade_class_reach,
    _upgrade_xp_card,
    _upgrade_xp_cards,
    # Before 2026-11-18 a run that started on its farming map still made the Before farming list's
    # trip to town and back unless the player ticked the skip; it is ticked now, once, for everyone:
    # a supply or a bag that needs a town is seen to by the farm loop itself anyway.
    _upgrade_once("skip_before_ticked", "skip_before_on_farm", (False, None), True),
    _upgrade_low_hp,
    # "Items with no rule: touch only what this run picked up" was ticked by default while it had no
    # effect. Gathering follows it now, so it is off until the player ticks it: a profile saves every
    # value, so a saved true is only that old default. Unticked once; a tick made after this stays.
    _upgrade_once("only_this_run_unticked", "only_this_run", (True,), False),
    # Before the blacksmith, "toolbox" was the ticked box's only value: it becomes the new default once;
    # "off" stays, and "toolboxes only" chosen after this stays too.
    _upgrade_once("repair_smith", "repair_with", ("toolbox", None), "toolbox_smith"),
    # "To end on a map without monsters, go home with the hearthstone first" is off unless the player
    # ticks it: switched off once for everyone (a profile saves every value, so a saved true is only
    # the old default). A tick made after this stays.
    _upgrade_once("end_hearthstone_off", "end_with_hearthstone", (True,), False),
    _fill_empty_numbers,
    _upgrade_empty_keys,
]

# The marks the one-time changes of a default above leave in a profile. A plain file without one of the
# SAVED_PROFILE_KEYS is no profile an older version saved: what it names was chosen, so its import starts
# with those changes marked as made (read_profile_import).
ONE_TIME_MARKS = ("shard_lists", "potions_auto", "pet_potions_auto", "sheet_quiet", "no_damage_quick",
                  "bag_really_full", "class_reach", "skip_before_ticked", "low_hp_defaults",
                  "only_this_run_unticked", "repair_smith", "end_hearthstone_off")
# What tells a profile as the app saved it from a file written by hand for a few choices: the app saves
# every value, these three since its first version, and a hand-made file hardly names them all. One of
# them proves nothing: the attack keys or the PK mode alone (PROFILE_MARKS) are a likely thing to write.
SAVED_PROFILE_KEYS = ("attack_keys", "hp_key", "sheet_every")


def save_profile(character: str, data: dict[str, Any]) -> None:
    """Save a profile. One from load_profile() writes only the values changed in it since it was
    read (or last saved), onto the file as it is now: a run that remembers its hearthstone square
    keeps the player's edits made while it ran (see Saved)."""
    extra = {_PROFILE_ID_KEY: character} if _profile_parts(character)[2] else None
    _write(profile_path(character), data, lambda: _load_profile(character), extra)


def has_profile(character: str) -> bool:
    if os.path.exists(profile_path(character)):
        return True
    name, server, entity_id = _profile_parts(character)
    if not entity_id:
        return False
    return os.path.exists(profile_path(character_profile(name, entity_id))) if server else os.path.exists(profile_path(name))


def _drop_character_specific(profile: dict[str, Any]) -> None:
    """Take out what only this character has learnt: CHARACTER_SPECIFIC_PROFILE_KEYS, and the places
    that refused its gathering that older versions kept inside "gathering" (engine/gathering.py)."""
    for key in CHARACTER_SPECIFIC_PROFILE_KEYS:
        profile.pop(key, None)
    gathering = profile.get("gathering")
    if isinstance(gathering, dict) and "refused" in gathering:
        profile["gathering"] = {k: v for k, v in cast(dict[str, Any], gathering).items() if k != "refused"}


def export_profile(character: str, path: str) -> None:
    """Write the character's portable, player-chosen settings to *path* atomically.

    The file has an explicit format/version rather than being a bare profile, so an app settings
    file or a random JSON file cannot be mistaken for a character import.  Character-specific
    readings stay in the destination profile when it is imported; see
    CHARACTER_SPECIFIC_PROFILE_KEYS.
    """
    profile = copy.deepcopy(load_profile(character))
    _drop_character_specific(profile)
    json.save(path, {"format": PROFILE_EXPORT_FORMAT, "version": PROFILE_EXPORT_VERSION,
                     "character": character, "settings": profile}, indent=2)


_BLANK = " \t\r\n\ufeff"         # what a file that holds "nothing" can hold: spaces, line ends, a stray byte order mark


def _read_json_file(path: str) -> Any:
    """The JSON of a file the player picked for an import, or a ValueError that says in plain words why
    not. The bytes go to json, which takes UTF-8 (a byte order mark from Notepad too), UTF-16 and UTF-32
    (what Notepad's "Unicode" and PowerShell's > write), so those files read as they are."""
    def read_all() -> bytes:
        with open(path, "rb") as f:
            return f.read()
    try:
        raw: bytes = json.retrying(read_all)
    except OSError as e:
        raise ValueError(_("couldn't read the file: {err}", err=e)) from None
    try:
        found = json.loads(raw)
    except UnicodeDecodeError:           # (an ANSI file with accents, or no text at all; a ValueError, so it comes first)
        raise ValueError(_("couldn't read the file: {err}",
                           err=_("it isn't text saved as UTF-8. In Notepad, use Save As and choose UTF-8 in the "
                                 "Encoding box"))) from None
    except RecursionError:                 # (thousands of nested brackets: not anybody's settings, and not a ValueError)
        raise ValueError(_("this isn't a character-settings file")) from None
    except json.JSONDecodeError as e:      # (the parser's own text is English and says "char 31"; say it plainly instead)
        if not e.doc.strip(_BLANK):
            why = _("it is empty")
        else:
            why = _("it isn't a valid JSON file (line {line}, column {column})", line=e.lineno, column=e.colno)
        raise ValueError(_("couldn't read the file: {err}", err=why)) from None
    except ValueError:                     # (anything else the parser refuses, such as a number of thousands of digits)
        raise ValueError(_("couldn't read the file: {err}", err=_("it isn't a valid JSON file"))) from None
    if _nested_deeper_than(found, MAX_NESTING):
        raise ValueError(_("this isn't a character-settings file"))
    return found


def _nested_deeper_than(value: object, limit: int) -> bool:
    """Whether objects and lists inside each other go more than *limit* levels down (the value itself
    being level 1). Walked a level at a time, with no recursion: the value is what must not be trusted
    with the stack."""
    level: list[Any] = [value] if isinstance(value, (dict, list)) else []
    depth = 1
    while level:
        if depth > limit:
            return True
        below: list[Any] = []
        for holder in level:
            inside = cast(dict[str, Any], holder).values() if isinstance(holder, dict) else cast(list[Any], holder)
            below.extend(item for item in inside if type(item) in (dict, list))      # (what JSON holds: no subclasses)
        level = below
        depth += 1
    return False


def _looks_like_the_apps_settings() -> str:
    return _("this looks like the application's settings file (settings.json), not a character's. To make a file "
             "that can be imported, open the Character menu and choose Export character settings")


def _looks_like_a_plan() -> str:
    return _("this looks like a plan, not a character's settings. To import a plan, go to the Plans tab, press the "
             "Applications key on the list and choose Import. To make a character's file, open the Character menu "
             "and choose Export character settings")


def _like_the_apps_settings(raw: dict[str, Any]) -> bool:
    """It holds keys that only the app's settings have (they share a few names with a profile)."""
    return len(raw.keys() & (APP_DEFAULTS.keys() - PROFILE_DEFAULTS.keys())) >= LOOK_ALIKE_KEYS


def _like_a_plan(raw: dict[str, Any]) -> bool:
    """It holds keys that only a plan has (a plan shares a few names with a profile)."""
    from .engine.plan import PLAN_DEFAULTS
    return len(raw.keys() & (PLAN_DEFAULTS.keys() - PROFILE_DEFAULTS.keys())) >= LOOK_ALIKE_KEYS


def _some_choices(raw: dict[str, Any]) -> bool:
    """A plain file with only some of a character's choices: at least one that neither the app's settings
    nor a plan has, and not looking like either of them. What one character learnt
    (CHARACTER_SPECIFIC_PROFILE_KEYS) is no choice: an import leaves it out."""
    from .engine.plan import PLAN_DEFAULTS
    own = PROFILE_DEFAULTS.keys() - APP_DEFAULTS.keys() - PLAN_DEFAULTS.keys() - CHARACTER_SPECIFIC_PROFILE_KEYS
    return bool(raw.keys() & own) and not _like_the_apps_settings(raw) and not _like_a_plan(raw)


def _not_a_character_file(raw: dict[str, Any]) -> str:
    """The sentence for a JSON object that is no character's settings: when the file is plainly another
    file of the app (a plan export, the app's settings, a plan) it says which and where a file that can
    be imported comes from, else the general text."""
    from .engine.plan import PLAN_EXPORT_FORMAT
    if "format" in raw:
        if raw["format"] == PLAN_EXPORT_FORMAT:
            return _looks_like_a_plan()
        return _("this isn't an Uncle Farmer character-settings file")
    if _like_the_apps_settings(raw):
        return _looks_like_the_apps_settings()
    if _like_a_plan(raw):
        return _looks_like_a_plan()
    return _("this JSON file doesn't contain any character settings")


def read_profile_export(path: str) -> tuple[str, dict[str, Any]]:
    """The character name and the settings of a file to import (see read_profile_import)."""
    source, profile, _left_out = read_profile_import(path)
    return source, profile


def read_profile_import(path: str) -> tuple[str, dict[str, Any], bool]:
    """Read a portable export or an ordinary existing profile without changing a profile.
    The third value is True when the file leaves some player choices out: they take their defaults.

    Before this feature existed, profiles were the portable format: players naturally keep and
    share ``profiles\\<character>.json``.  Those files remain supported.  An envelope is still
    preferred for new exports because it carries the source character and an explicit version.

    What is accepted: a JSON object that is either an export (the format and the version of
    PROFILE_EXPORT_FORMAT, a character name and its settings: no mark of a profile needed, it is
    ours) or a plain file, which has no ``format``: one that holds a mark of a profile (one of the
    PROFILE_MARKS, whatever else it holds) or one with only some of a character's choices
    (_some_choices).  Anything else is refused with a ValueError, whose text says what the file looks
    like when it is another file of the app (settings.json, a plan).  An import replaces all of a
    character's choices: a file must not be taken for a profile because it shares a name with one (the
    app's settings share game_speech, a plan drop_keep_minutes and level_keep_xp), and the choices a
    file doesn't name go back to their defaults. What a plain file does name is taken as written
    (ONE_TIME_MARKS), unless it is a profile as the app saved it (it holds all the SAVED_PROFILE_KEYS):
    that one, like an export, is brought up to date as when it is loaded.

    A file that cannot be read (missing, empty, not text, not JSON) or that nests more than
    MAX_NESTING levels is refused in plain words as well, never with the parser's own text and never
    with an error that is not a ValueError.
    """
    raw = _read_json_file(path)
    if not json.is_object(raw):
        raise ValueError(_("this isn't a character-settings file"))
    if "format" in raw:
        if raw.get("format") != PROFILE_EXPORT_FORMAT:
            raise ValueError(_not_a_character_file(raw))
        if raw.get("version") != PROFILE_EXPORT_VERSION:
            raise ValueError(_("this character-settings file is from an unsupported version"))
        source = raw.get("character")
        data = raw.get("settings")
        if not isinstance(source, str) or not source.strip():
            raise ValueError(_("the character-settings file has no character name"))
        if not json.is_object(data):
            raise ValueError(_("the character-settings file has no settings"))
    else:
        # A plain file: one with a mark of a profile (PROFILE_MARKS), or with only some of a character's
        # choices (_some_choices): the import question says when every other choice goes back to its
        # default (see import_confirmation). The app's settings.json and plans are refused:
        # they share a few names with a profile (game_speech, drop_keep_minutes, level_keep_xp), and
        # without this an unrelated JSON object would silently become default profile settings.
        if not _a_profile(raw) and not _some_choices(raw):
            raise ValueError(_not_a_character_file(raw))
        data = raw
        base = os.path.basename(path)
        source = base[:-len(".unclefarmer-profile.json")] if base.endswith(".unclefarmer-profile.json") \
                 else os.path.splitext(base)[0]
        identity = raw.get(_PROFILE_ID_KEY)
        if isinstance(identity, str) and identity.strip():
            # the saved profile of an identified character is that character's own key, as an export
            # names it ("Hero--S1--7" is only the name of its file, and the key of no profile); read
            # here, before _drop_character_specific takes the identity out of what is imported
            source = identity
    try:
        # Validate every known field before a caller asks to replace anything.  Extra fields are
        # retained by Profile so a newer Uncle Farmer can share settings with an older one.
        profile = Profile.model_validate({**copy.deepcopy(PROFILE_DEFAULTS), **copy.deepcopy(data)}).model_dump()
    except ValidationError as e:
        fields = ", ".join(str(err["loc"][0]) for err in e.errors() if err["loc"])
        if "," in fields:
            raise ValueError(_("the character-settings file has invalid settings: {fields}", fields=fields)) from None
        raise ValueError(_("the character-settings file has an invalid setting: {fields}",
                           fields=fields or _("data"))) from None
    except RecursionError:       # (MAX_NESTING keeps a file out of this; a stack already deep leaves little room)
        raise ValueError(_("this isn't a character-settings file")) from None
    _drop_character_specific(profile)
    left_out = set(PROFILE_DEFAULTS) - CHARACTER_SPECIFIC_PROFILE_KEYS - set(data)
    if "format" not in raw and not all(key in raw for key in SAVED_PROFILE_KEYS):
        profile.update(dict.fromkeys(ONE_TIME_MARKS, True))      # (written by hand: kept as written)
    return str(source).strip(), _upgrade(profile), bool(left_out)


def import_profile(character: str, imported: dict[str, Any]) -> None:
    """Replace player choices for *character*, retaining its own learned game facts.

    Call read_profile_export first, show the user what will happen, then call this routine.  The
    final write uses save_profile's normal atomic, locked-file-aware path.
    """
    current = load_profile(character)
    profile = copy.deepcopy(dict(imported))     # a plain dict: an import replaces, it isn't merged
    for key in CHARACTER_SPECIFIC_PROFILE_KEYS:
        if key in current:
            profile[key] = current[key]
        else:
            profile.pop(key, None)          # (a destination that has none of its own gets none of the source's)
    save_profile(character, profile)
