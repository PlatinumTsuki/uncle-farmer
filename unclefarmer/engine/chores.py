"""Daily chores: what a character can do once a game day, done for it in one run.

The game's day starts at 00:00 GMT (daily.game_day). Each chore is written down per character in
logs/chores/<name>.json once it is done, or once the game shows there is nothing left of it today,
so a restart never donates twice or enters a second secret room. It is written for the day the chore
began in (a chore that runs past the reset isn't written for the new day). Chests, rebirths and
builds are also counted as each is made ("_made"), so a run cut short never makes more than set, and
a number raised later that day makes the rest (quota, done_for). A second menu that doesn't come is
asked for again, 3 asks in all (town.open_section_asked). "check only" walks to each NPC, reads the
menu and says what it would do, pressing nothing that collects, spends or enters.

Menus as the game shows them (logged sessions and the survey, 2026-10-11):
  bank (any city's Bank receptionist)   "get deposit income"; "Value Product" -> "get income" per card,
                                        each card's entry with a command of its own. Both stay listed
                                        once collected: only the money in the bag or the game's words
                                        tell what came of one
  hunting bounties (Guard Captain Suke, Chancellor Bren, General Paul, Colonel Demar): "Collect hunting
                                        bountie". No daily chore: each officer pays for bosses of his
                                        own, and only after the player landed the killing blow, so it
                                        is done on request (Tools, Hunting bounties; `bounties`)
  pet rebirth (any city's Pet Trainer)  "Get Rebirth" -> "Please choose a pet" ("Wild Eagle>><< max":
                                        the kind, then the name the player gave it; the pet panel and
                                        so the character scan shorten the kind: "Eagle max") -> "You
                                        still have 2 free Pet Rebirth times today; press here to
                                        Rebirth". Each rebirth closes the menu: the next one starts
                                        from the trainer again, and the count on the page is what
                                        says the last one was made. Once the free ones are used it reads
                                        "fee 50 diamonds": never pressed. A rebirth can't be undone: none
                                        is made when several pets answer the choice, nor once the pet's
                                        assets reach the value set, or can't be read with one set
  gang donation (Head of inner hall, 40,40)   "Donation" -> "donate 10000 Arnebia, can get ..."
                                        (20000 Arnebia, 20 diamonds; still offered once donated) ->
                                        "Are you sure you want to donate 10000 Arnebia to the gang?" ->
                                        "Thank you for your donation", or "already donated today" (once
                                        a day). Written down only on those words, or the arnebia gone
  gang construction                     building costs nothing: it PAYS ("construction general, When
                                        build, each time can get 3000gang contributions; 3000gang
                                        points; 6000 Arnebia" - a soldier's rank gets 1000/1000/0).
                                        Places: "Level 5 Magic Cannon Construction" and "Level 5 Supply
                                        Camp Construction" (both at 43,15 while the gang builds them; each
                                        one under way closes one post: "There are corresponding
                                        construction mission, and the construction of the West encampment
                                        reinforced construction is closed", with no menu; with none under
                                        way both posts are open), the inner hall's West / East encampment reinforced
                                        construction (6,11 / 75,11, "build"), and the gang's highlands
                                        (Highland Entrance 41,2: "Occupied Highlands" -> "the own Gang's
                                        Highland 38", one line each; "Gang Highlands" lists every
                                        gang's). All are map 3701: arrival near 30,5, the Crystal Turret
                                        just south of 30,26, the Wall barricade at 31,55; each says "the
                                        completeness is 97.5%", "Each time of repair can get ..." and
                                        "repair" (it is taken at 100% too), and takes one repair a day in
                                        whichever highland. The Teleportation circle's "Return to
                                        Main mansion" goes back to the inner hall. Builds and repairs
                                        share one limit, TWO a day wherever they are made: the third
                                        answers "you've already built twice today". On the day a
                                        character joins a gang it can neither donate nor build. A
                                        refusal is said (IN op=60); the reward comes as
                                        another message the agent doesn't keep. A day without building
                                        lowers the player's gang construction level. A place that pays
                                        no arnebia (a soldier's rank) gives nothing to see, so it is
                                        asked again until it says it was built at today.
  breed beast (Animal Shed, 29,50)      "Breeding King beetle; 85.0% complete; press to feed" ("each
                                        feed can get 500 gang contributions, 500 gang points and 2000
                                        arnebia. Are you sure you want to feed?"): free, apart from
                                        the two builds. Once fed: "You have fed today". A feed is
                                        written down on its arnebia or on those words, else asked
                                        again.
  contribution chests (Guard Captain Suke, who patrols near 302,129 on Tuneful Wetland 1081)
                                        "Exchange Contribution Chest" -> a question that "requires 5000
                                        contributions" -> Confirm; two a day, then "Exceeded times"; "Not
                                        enough gang contributions" when short. Each exchange starts from him.
                                        The price is the contribution earned at the top level (the
                                        character sheet's "Contribution"), not the "Gang Contributions"
                                        that buy things in the gang.
  secret room (Instructor Hargard, Cody or Kay)   "Secret room training" -> "Enter the secret room to
                                        practice" -> "Today's secret room training time is 3 hours, and
                                        you can enter 8 more times" and "Level 70 ocean shard secret
                                        room 1 Number of people 9/12". Inside, the Secret room Manager:
                                        "Please select the assistant you want to summon" ->
                                        "Summoned snowflake prince" ...; afterwards "Share Arnebia" ->
                                        "Choose a player; 0/5" -> "Ally; Sorceress; female ; level
                                        79". The assistant kills for you (you can't fight or call pets
                                        there). Sharing is 5 times a day and once in each half hour of
                                        the clock (:00-:30, :30-:00), and both players get a random
                                        amount of arnebia: in at 10:28, one share, another at 10:30,
                                        and out. Time inside counts against the day's drop time, so a
                                        farming run leaves for such a visit just before a half hour
                                        and comes back.
"""

from __future__ import annotations

import contextlib
import copy
import os
import re
import time
from collections.abc import Callable, Collection, Generator, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from .. import atlas, daily, jsonio, keepkeys, knowledge, paths, settings, travel
from ..clock import clock_for
from ..i18n import _
from . import beasts, crafting, dungeonday, gearthrow, secretroom, town, transactions, turretfire
from .bot import CONFIRM, Bot, Stopped
from .botparts.base import DayOver, GameBroken, GameLost, Respawned, WrongCharacter
from .chorerules import STARTS_MOST, at_the_stop, past_the_stop, problem, untried
from .secretroom import practice_left

# (run in this order: the donation after construction and the feeding, so that what they pay is there for it)
CHORES = ("bank", "pet_rebirth", "contribution_chests", "construction", "firing", "feed", "donation", "secret_room")
DEFAULTS: dict[str, Any] = {
    "bank": True,
    "bounty_officers": [],            # Tools, Hunting bounties: the officers to visit (not a daily chore)
    "pet_rebirth": False, "pet": "", "rebirths": 2,
    "rebirth_stop": 0,                # no rebirth once the pet has this many assets (0: none set)
    "donation": "off",                # off, 10000, 20000 or diamonds
    "construction": 0,                # builds a day, over every place to build (the game allows 2)
    "feed": False,                    # feed the gang's breed beast at the Animal Shed
    "contribution_chests": False,     # exchange contribution for chests (5000 each; not gang contribution)
    "chest_count": 2,                 # ... this many a day (the game allows 2)
    "build_highlands": True,          # where builds may go: the gang's highlands,
    "build_taken_highlands": False,   # ... those it took from other gangs too (with build_highlands)
    "build_cannon": True,             # ... the Magic Cannon under construction,
    "build_supply": True,             # ... the Supply Camp under construction,
    "build_posts": True,              # ... the East and West posts
    "build_first": "highlands",       # which go first (BUILD_FIRST): the highlands, or the posts and camps
    "fire": False,                    # fire each listed turret once a day (engine/turretfire.py)
    "fire_turrets": [],               # ... the highlands whose turret this character keeps
    "fire_aim": "other",              # ... "own": our gang's area, "other": other gangs' highlands
    "fire_area": "lake",              # ... our area: main mansion, mining area or lake
    "fire_part": "turret",            # ... turret, wall or highest
    "fire_limit": 50,                 # ... a target at or below this percent isn't fired at
    "fire_targets": [],               # ... [{"gang", "highland"}], with the limit
    "fire_fallback": [],              # ... the same, when no target can be hit, without the limit
    "fire_spare": [],                 # ... players never shot in our area
    "fire_spare_who": "everyone",     # ... and who else there: turretfire.WHO
    "secret_room": False, "room": "", "assistant": 1,
    "share_with": "", "share_anyone": True,
    "practice_kept": 0,               # the window's minutes while the use chosen doesn't practise
    "practice_minutes": 0,            # stay this long to practise (0: in, share, out)
    "share_trips": True,              # a farming run leaves to share just before a half hour
    "trip_lead": 10,                  # ... this many minutes before it (the walk there included)
    "before_farming": False,          # a farming run does the day's chores first
}
DONATIONS = {"10000": (r"donate 10000 Arnebia", 10000), "20000": (r"donate 20000 Arnebia", 20000),
             "diamonds": (r"donate 20 diamonds", 0)}
BOUNTY_OFFICERS = ("Guard Captain Suke", "Chancellor Bren", "General Paul", "Colonel Demar")
BOUNTY = r"(?i)Collect hunting bount(?:y|ie)"
BOUNTY_ROW = r"(?i)^\s*(collect|claim|receive|get)\b(?!\s+hunting)"     # a list of bounties, if the game shows one
HEAD = ("Head of inner hall", (40, 40))          # the same cells in every gang base
# at the inner door, on the outer hall's side: "Enter Inner hall", for the gang's own members
HALL_GUARD = ("Inner hall Guard", (38, 62))
NO_ENTRY = re.compile(r"^\s*no entry\b", re.I)    # the guard's answer in another gang's base (allies' too)
HALL_WAIT = 5.0                                   # seconds the guard's door is given to take us in
SHED = ("Animal Shed", (29, 50))
CHEST_OFFICER = "Guard Captain Suke"
CHEST_MAP, CHEST_SPOT = 1081, (302, 129)
CHEST_ITEM = "contribution chest"
CHESTS_A_DAY = 2
CHEST_COST = 5000
CHEST_WAIT = 3.0              # seconds an exchanged chest gets to reach the bag
EXCHANGE = r"^\s*Exchange Contribution Chest"
CHEST_PRICE = re.compile(r"requires 5000 contributions", re.I)   # nothing is confirmed without it
CHESTS_OVER = re.compile(r"exceeded times", re.I)
CHEST_POOR = re.compile(r"not enough gang contributions|insufficient contributions", re.I)
CHEST_HEAVY = re.compile(r"\boverweight\b", re.I)        # the game's weight refusal, after Confirm
FEED = r"press to feed|want to feed"
FED_TODAY = re.compile(r"you have fed today", re.I)
THANKS = re.compile(r"thank you for your donation", re.I)
DAILY_BUILDS = 2              # builds and repairs together, wherever they are made
TWICE = re.compile(r"built twice today", re.I)
ALREADY = re.compile(r"repaired the .+ today|participated in this construction today", re.I)
POSTS_CLOSED = re.compile(r"construction of the .+ is closed", re.I)
NEW_MEMBER = re.compile(r"cannot (?:build|donate) on the (?:first )?day", re.I)
COMPLETE = re.compile(r"(?:the completeness is|(?:^|[;|]\s*)Completed)\s+([\d.]+)\s*%", re.I)
ANSWER_WAIT = 0.5             # seconds a spoken answer gets to arrive after a menu without the entry
# _build_at's answers
BUILT, MADE_TODAY, TWICE_MADE, JOINED, CLOSED, NOTHING = "built", "made today", "twice", "joined", "closed", ""
POSTS = (("West encampment reinforced construction", (6, 11)),
         ("East encampment reinforced construction", (75, 11)))
BUILD_PLACES = ("build_highlands", "build_cannon", "build_supply", "build_posts")
BUILD_FIRST = ("highlands", "posts")    # damaged highlands first, or the posts and camps first
CAMPS = (("build_cannon", re.compile(r"^Level\s+\d+\s+Magic Cannon Construction$", re.I)),
         ("build_supply", re.compile(r"^Level\s+\d+\s+Supply Camp Construction$", re.I)))
BUILD = r"^\s*(build|repair)\s*$"          # the entry that builds (a site) or repairs (a highland defence)
REWARD = re.compile(r"each time (?:of repair )?can get[^;]*;[^;]*;\s*(\d+)\s*Arnebia", re.I)
HIGHLAND_GATE = ("Highland Entrance", (41, 2))
HIGHLAND_HOME = ("Teleportation circle", r"Return to Main mansion")
HIGHLAND_HOME_STAND = (29, 4)
HIGHLAND_MAP = travel.HIGHLAND_MAP
LIST_ASKS = 3                     # asks for the Occupied Highlands list, as for the other NPC menus
# Every highland is the same map. Where a player stands to repair: the Wall barricade (31,55) answers
# from its south side only (hand runs stood at 31,57-59); from the north the game won't select it.
HIGHLAND_SITES = (("Crystal Turret", (30, 26)), ("Wall barricade", (31, 58)))
OWN_HIGHLAND = r"own Gang.s Highland\s+(\d+)"
# Occupied Highlands lists a highland taken from another gang under that gang's name: "<gang> Gang's
# Highland 208" beside "the own Gang's Highland 80" (read live 2026-11-26; Gang Highlands lists only our own).
HELD_HIGHLAND = r"Gang.s Highland\s+(\d+)"
NEXT_PAGE = r"^\s*next\s*page"
MOST_PAGES = 20
# A walk round a gang base (gathering looks for its area entrances this way): the game shows what is
# within about 30 tiles, so a half (80 x 60) takes four stops; the inner hall is the north half.
INNER_SWEEP = ((20, 15), (60, 15), (60, 45), (20, 45))
OUTER_SWEEP = ((20, 75), (60, 75), (60, 105), (20, 105))
MANAGER = "Secret room Manager"
SLOT = 1800                   # the clock's half hours: one share in each
SHARES_A_DAY = 5
WAIT_MAX = 6 * 60             # in the room, wait this long at most for the next half hour's share
SHARE_ANSWER = 3.0            # seconds the game is given to say what became of a share
ASKS = 3                      # an assistant or the way out that doesn't come is asked for this many times
NO_ENTRY_LEFT = "_no_entry"   # in the day's list: the game gives no secret room entry any more today
NO_TIME_LEFT = "_no_practice"  # ... nor any practice time
# what the secret room is used for (the chores' "room_use"): not at all, to share arnebia, to practise, or both
ROOM_USES = ("off", "share", "train", "both")
SHARING = ("share", "both")
PRACTISING = ("train", "both")
PASS_MOST = 5                 # players who have just received a share passed over in one go, at most
REOPEN = 1.5                  # seconds before the Manager is asked again (too soon: "Action cooldown")
RECHECK = 120.0               # in the room with this half hour unshared: looked again for someone this often
PRACTISED = "_practised"      # in the day's list: seconds the daily chore has practised already
TRIP_MISSES = "_room_misses"  # ... farm trips in a row that shared nothing
TRIP_PAUSE = "_room_pause"    # ... no farm trip before this time
PAUSE_AFTER = 2               # this many such trips
PAUSE = 2 * 3600              # ... and this long without one
TRIP_CHECK = 20.0             # seconds between a farming run's looks at whether a share trip is due
ROOM = re.compile(r"Level\s+(\d+)\s+(.+?)\s+secret room\s+(\d+).*?Number of people\s*(\d+)\s*/\s*(\d+)", re.I)
PLAYER = re.compile(r"^\s*([^;]+?)\s*;\s*[A-Za-z]+\s*;\s*(?:male|female)\b", re.I)
BANK_MENU = r"in the bank|get deposit income|Value Product|deposit diamonds|withdraw the diamonds"
DEPOSIT = r"^\s*get deposit income"
VALUE_PRODUCT = r"^\s*Value Product"
GET_INCOME = r"^\s*get income"      # one for each card, all worded alike
NO_DEPOSIT = re.compile(r"you have (?:no deposit|0 diamonds?) in the bank", re.I)
NOTHING_MORE = re.compile(r"gotten the income|already|today|no (?:deposit|income)|nothing", re.I)    # said by the bank
NO_CARD = re.compile(r"no value product|(?:do not|don'?t|haven'?t|have not)\b.{0,40}?(?:value product|card)", re.I)
FREE_REBIRTH = r"(\d+)\s+free Pet Rebirth times today"      # the pet page's own count of what is left today
FEE_REBIRTH = r"rebirth,?\s*fee\b"  # "Press to  rebirth, fee 50 diamonds": the free ones are used
FREE_A_DAY = 2
SHORT_KIND = 4                      # pet_rank: an unnamed pet's kind, shortened as the character scan has it
MADE = "_made"                # in the day's list: {chore: what has been made of it today}
# ... {"pet", "assets"} when the day's rebirths ended because the pet's assets reached the value set
STOPPED_AT = "_rebirth_stop"
COUNTED = ("pet_rebirth", "contribution_chests", "construction")      # done as many times as set
# in the day's list: {chore: {"n", "set"}} - the tries at the start of runs that didn't finish it, and
# the settings they were made with (chorerules.STARTS_MOST)
START_TRIES = "_start_tries"
TRIED_WITH = {"pet_rebirth": ("pet", "rebirths", "rebirth_stop"), "contribution_chests": ("chest_count",),
              "construction": ("construction", *BUILD_PLACES, "build_taken_highlands", "build_first"),
              "donation": ("donation",),
              "secret_room": ("secret_room", "room_use", "room", "assistant", "share_with", "share_anyone",
                              "practice_minutes")}


def label(chore: str) -> str:
    return {"bank": _("bank income"), "pet_rebirth": _("pet rebirth"),
            "donation": _("gang donation"), "construction": _("gang construction"),
            "firing": _("turret firing"),
            "feed": _("Animal Shed feeding"),
            "contribution_chests": _("Contribution Chests"),
            "secret_room": _("secret room")}[chore]


def config(p: dict[str, Any]) -> dict[str, Any]:
    """The profile's chores, with every setting filled in."""
    own: dict[str, Any] = p.get("chores") or {}
    return {**copy.deepcopy(DEFAULTS), **own}     # never the defaults' own lists and dicts


def room_use(cfg: dict[str, Any]) -> str:
    """What the secret room is for (ROOM_USES). The choice the window saves stands while it agrees with
    the older keys, which a published version still reads and writes ("secret_room": sharing is on);
    else they say it: sharing with minutes of practice is both, without it sharing only."""
    use = cfg.get("room_use")
    share = bool(cfg.get("secret_room"))
    if use in ROOM_USES and (use in SHARING) == share:
        if use == "both" and not int(cfg.get("practice_minutes") or 0):
            return "share"       # (an older version's "in, share, out")
        return str(use)
    if not share:
        return "off"
    return "both" if int(cfg.get("practice_minutes") or 0) > 0 else "share"


def wanted(cfg: dict[str, Any], chore: str) -> bool:
    if chore == "secret_room":
        return room_use(cfg) != "off"
    if chore == "donation":
        return cfg.get("donation", "off") in DONATIONS
    if chore == "construction":
        return int(cfg.get("construction") or 0) > 0 and any(cfg.get(k, True) for k in BUILD_PLACES)
    if chore == "pet_rebirth":
        return bool(cfg.get("pet_rebirth")) and bool((cfg.get("pet") or "").strip())
    if chore == "firing":
        return turretfire.wanted(cfg)
    return bool(cfg.get(chore))


# ---------------------------------------------------------------------------------------- the done list
def who(b: object) -> str | None:
    """The character a bot's chores are kept for: its own profile key when the run knows it (two
    characters can share a name on different servers), else its name."""
    return getattr(b, "profile_key", None) or getattr(b, "character", None)


def _ledger(name: str | None) -> str:
    """The done list's file: one for each confirmed character identity, or per name if unknown."""
    server = settings.profile_server(name or "")
    entity_id = settings.profile_id(name)
    name = settings.profile_name(name)
    stem = paths.safe_name(name or "unknown")
    if entity_id:
        if server:
            stem += "--" + paths.safe_name(server)
        stem += "--" + paths.safe_name(entity_id)
    return os.path.join(paths.LOGS, "chores", stem + ".json")


def _other_server_ledger(name: str, entity_id: str, own: str) -> bool:
    """Whether an old ID-only ledger could belong to another now-known server character."""
    prefix = paths.safe_name(name) + "--"
    suffix = "--" + paths.safe_name(entity_id) + ".json"
    try:
        filenames = os.listdir(os.path.dirname(own))
    except OSError:
        return False
    for filename in filenames:
        middle = filename[len(prefix):-len(suffix)] if filename.startswith(prefix) and filename.endswith(suffix) else ""
        if middle and os.path.join(os.path.dirname(own), filename) != own:
            return True
    return False


def done_today(name: str | None, day: str | None = None) -> dict[str, Any]:
    """{chore: {"at", "note"}} of what is done this game day. A character with its own key and no
    list of its own yet starts from a safe older list, so chores done earlier today aren't done
    twice without accidentally importing another server's work."""
    try:
        return _done_today(name, day or daily.game_day())
    except OSError:
        return {}


def _done_today(name: str | None, day: str) -> dict[str, Any]:
    """done_today(), but a list that is there and can't be read raises OSError instead of reading
    as nothing done: put() saves what it gets back, and that wrote every earlier mark away. A
    broken list (not JSON) still reads as nothing done."""
    path = _ledger(name)
    if not os.path.exists(path) and settings.is_character_profile(name or ""):
        display_name = settings.profile_name(name)
        server = settings.profile_server(name or "")
        entity_id = settings.profile_id(name)
        id_only = settings.character_profile(display_name, entity_id)
        old_path = _ledger(id_only)
        if not server or not os.path.exists(old_path) or not _other_server_ledger(display_name, entity_id or "", path):
            path = old_path if os.path.exists(old_path) else _ledger(display_name)
        else:
            path = _ledger(display_name)
    with jsonio.lock_for(path):
        try:
            data: object = jsonio.read(path, {})
        except ValueError:
            return {}
    if not jsonio.is_object(data):
        return {}
    done: object = data.get("done") or {}
    return dict(done) if jsonio.is_object(done) and data.get("day") == day else {}


def mark(name: str | None, chore: str, note: str, day: str | None = None, made: int | None = None,
         stopped: object = None) -> None:
    """made: how many of a counted chore were made, when that is why it is done (done_for).
    stopped: the STOPPED_AT of pet rebirth, when the value set is why it is done."""
    entry: dict[str, Any] = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "note": note}
    if made is not None:
        entry["made"] = made
    elif stopped is not None:
        entry["stopped"] = stopped
    put(name, chore, entry, day)


def put(name: str | None, key: str, value: object, day: str | None = None) -> None:
    """One entry of this game day's list (a chore, or "_shares": the half hours shared in)."""
    day = day or daily.game_day()
    path = _ledger(name)
    # The whole read-change-save holds the list's lock, and the save is atomic with a temporary
    # file of its own: two marks at once used to share one ".tmp" name and both read the old list,
    # so one mark was lost (or the second os.replace failed). OSError when the list couldn't be
    # read or saved: then nothing was marked.
    with jsonio.lock_for(path):
        today = daily.game_day()
        if day != today and _list_day(path) == today:
            return                  # yesterday's entry, written after the reset: today's list stays
        done = _done_today(name, day)
        done[key] = value
        jsonio.save(path, {"day": day, "done": done, **_day_extras(path, day)}, indent=1)


def _list_day(path: str) -> str:
    """The game day a list is of ("" for none, or a broken one)."""
    try:
        got: object = jsonio.read(path, {})
    except ValueError:
        return ""
    return str(got.get("day") or "") if jsonio.is_object(got) else ""


def _day_extras(path: str, day: str) -> dict[str, Any]:
    """The keys this game day's list holds that this version doesn't know (a newer version's), to be written back
    with it. Only while the list is this day's: a new day starts a list of its own (what it held was about
    another day), and a list that can't be read or isn't an object gives none."""
    try:
        got: object = keepkeys.patiently(lambda: jsonio.read(path, {}))     # (waited for: a write without it loses the keys)
    except (OSError, ValueError):
        return {}
    if not jsonio.is_object(got) or got.get("day") != day:
        return {}
    return keepkeys.unknown(got, ("day", "done"))


def due(name: str | None, cfg: dict[str, Any], start: bool = False) -> list[str]:
    """The chores cfg turns on that aren't done this game day. start: at the start of a plan or
    script, so without those that have had their tries for the day (start_tries)."""
    done = done_today(name)
    return [c for c in CHORES if wanted(cfg, c)
            and (not done_for(done.get(c), cfg, c) or (c == "firing" and turretfire.unfired(name, cfg)))
            and not (start and start_tries(name, cfg, c) >= STARTS_MOST)]


def _tried_with(cfg: dict[str, Any], chore: str) -> str:
    """The settings of a chore as one text: changed (a name corrected, say), its tries start over."""
    if chore == "firing":
        return repr(turretfire.firing_settings(cfg))
    return repr([cfg.get(key) for key in TRIED_WITH.get(chore, ())])


def start_tries(name: str | None, cfg: dict[str, Any], chore: str) -> int:
    """How many starts of plans and scripts tried this chore this game day without finishing it, with
    its settings as they are."""
    got: object = done_today(name).get(START_TRIES)
    row: object = got.get(chore) if jsonio.is_object(got) else None
    if not jsonio.is_object(row) or row.get("set") != _tried_with(cfg, chore):
        return 0
    n: object = row.get("n")
    return max(0, n) if isinstance(n, int) else 0


def _count_start_try(b: Bot, cfg: dict[str, Any], chore: str, began: str) -> None:
    """One more start that didn't finish the chore (of the game day it began in). One start counts
    one try at most, however often its chores run (a Before farming step, the box, after a death)."""
    if daily.game_day() != began:
        return
    name = who(b)
    counted: set[tuple[str | None, str, str]] = getattr(b, "chores_tried", None) or set()
    if (name, chore, began) in counted:
        return
    b.chores_tried = counted | {(name, chore, began)}
    n = start_tries(name, cfg, chore) + 1

    def write() -> None:
        got: object = _done_today(name, began).get(START_TRIES)     # (unreadable: OSError, never written over)
        every: dict[str, Any] = dict(got) if jsonio.is_object(got) else {}
        every[chore] = {"n": n, "set": _tried_with(cfg, chore)}
        put(name, START_TRIES, every, began)
    save_day(b, write)
    if n >= STARTS_MOST:
        b.log(_("{chore}: not finished after {n} tries at the start of runs today - left until the next game day "
                "(Tools, Daily chores still tries it)", chore=label(chore), n=n))


def without_practice(cfg: dict[str, Any]) -> dict[str, Any]:
    """cfg with no practising in the secret room, for the chores of a run that was refused at its
    start: the practice spends drop time and gives experience, the very things a refusal keeps."""
    use = room_use(cfg)
    if use not in PRACTISING:
        return cfg
    share = use in SHARING
    return {**cfg, "room_use": "share" if share else "off", "secret_room": share, "practice_minutes": 0}


def without_room(cfg: dict[str, Any]) -> dict[str, Any]:
    """cfg with the secret room left alone, not even to share."""
    return {**cfg, "room_use": "off", "secret_room": False, "practice_minutes": 0}


def quota(cfg: dict[str, Any], chore: str) -> int:
    """How many of a counted chore (COUNTED) the player wants made in a day; 0 for the others."""
    if chore == "contribution_chests":
        return max(1, min(int(cfg.get("chest_count") or CHESTS_A_DAY), CHESTS_A_DAY))
    if chore == "construction":
        return max(0, min(int(cfg.get("construction") or 0), DAILY_BUILDS))
    if chore == "pet_rebirth":
        return max(0, int(cfg.get("rebirths") or 2))
    return 0


def rebirth_stop(cfg: dict[str, Any]) -> int | None:
    """The assets at which the chosen pet is no longer rebirthed: 0 when no value is set, None when
    what is saved can't be read - then nothing is rebirthed."""
    got: object = cfg.get("rebirth_stop", 0)
    if isinstance(got, str):
        got = got.strip() or 0
        if isinstance(got, str) and got.isdecimal():
            got = int(got)
    if isinstance(got, bool) or not isinstance(got, int) or got < 0:
        return None
    return got


def _still_reached(stopped: dict[str, Any], cfg: dict[str, Any]) -> bool:
    """The value the day's rebirths ended at still holds them back: the same pet, and a value set
    that its assets had reached."""
    stop, assets = rebirth_stop(cfg), stopped.get("assets")
    return (_words(str(stopped.get("pet") or "")) == _words(str(cfg.get("pet") or ""))
            and bool(stop) and isinstance(assets, int) and assets >= (stop or 0))


def done_for(entry: object, cfg: dict[str, Any], chore: str) -> bool:
    """The day's mark `entry` says this chore is over for the settings as they are. One marked because
    as many were made as the player set ("made") is due again once they raise that number; one marked
    because the pet reached the value set ("stopped"), once they raise or remove it, or choose
    another pet."""
    if entry is None:
        return False
    if not jsonio.is_object(entry):
        return True
    stopped: object = entry.get("stopped")
    if chore == "pet_rebirth" and jsonio.is_object(stopped):
        return _still_reached(stopped, cfg)
    made: object = entry.get("made")
    return not isinstance(made, int) or made >= quota(cfg, chore)


@dataclass(frozen=True)
class Made:
    """What has been made today of a counted chore."""
    n: int = 0                          # made by the bot
    places: tuple[str, ...] = ()        # construction: where it built
    used: tuple[str, ...] = ()          # ... and where the game says it was built already today

    @property
    def total(self) -> int:
        return self.n + len(self.used)


def _names(value: object) -> tuple[str, ...]:
    return tuple(x for x in value if isinstance(x, str)) if jsonio.is_array(value) else ()


def made_today(name: str | None, chore: str, day: str | None = None) -> Made:
    got: object = done_today(name, day).get(MADE)
    row: object = got.get(chore) if jsonio.is_object(got) else None
    if not jsonio.is_object(row):
        return Made()
    n: object = row.get("n")
    return Made(max(0, n) if isinstance(n, int) else 0, _names(row.get("places")), _names(row.get("used")))


def save_day(b: Bot, write: Callable[[], object]) -> None:
    """write() into the day's list. A list that can't be saved (another program holding the file) is
    said, and the run goes on: it is not a lost game."""
    try:
        write()
    except OSError as e:
        b.log(_("couldn't write down what was done today: {err}", err=e), speak=True)


def note_made(b: Bot, chore: str, day: str, place: str = "", used: bool = False) -> None:
    """One more of a counted chore made in the game day `day`, written at once: a run cut short after
    it must never make more than the player set. used: the game says `place` was built at already
    today (not by a build this list knows of)."""
    name = who(b)

    def write() -> None:
        got: object = _done_today(name, day).get(MADE)      # (unreadable: OSError, never written over)
        every: dict[str, Any] = dict(got) if jsonio.is_object(got) else {}
        old: object = every.get(chore)
        row: dict[str, Any] = dict(old) if jsonio.is_object(old) else {}
        if used:
            if place not in _names(row.get("places")):     # (else: our own build, counted already)
                row["used"] = [*_names(row.get("used")), place]
        else:
            n: object = row.get("n")
            row["n"] = (max(0, n) if isinstance(n, int) else 0) + 1
            if place:
                row["places"] = [*_names(row.get("places")), place]
        every[chore] = row
        put(name, MADE, every, day)
    save_day(b, write)


@contextlib.contextmanager
def _counted_if_cut(b: Bot, chore: str, day: str, place: str = "") -> Generator[None]:
    """Around a press that makes one of the day's (a chest, a rebirth, a build): cut short by Stop, a
    death or a lost game, it is written down as made all the same."""
    try:
        yield
    except BaseException:
        note_made(b, chore, day, place)
        raise


# ---------------------------------------------------------------------------------------- running them
def run(b: Bot, cfg: dict[str, Any], check_only: bool = False, only: Collection[str] | None = None,
        start: bool = False, refused: bool = False, drop_kept: bool = False) -> list[tuple[str, str]]:
    """Every chore cfg turns on (only: just those) that isn't done today. [(chore, what happened)].
    start: done at the start of a plan or script, so a chore that can't finish gets STARTS_MOST
    tries a day there (the Daily chores menu always tries). refused: the run was refused at its
    start and won't farm, drop_kept: for the drop time the player keeps (_room_when_refused).
    b.chore_problems: the chores something went wrong with."""
    out: list[tuple[str, str]] = []
    b.chore_problems = []
    if dungeonday.over(b):       # (a run with dungeons whose public farming is over: as a refused start)
        refused, drop_kept = True, drop_kept or b.public_off == dungeonday.DROP
    if refused and (not only or "secret_room" in only):
        cfg = _room_when_refused(b, cfg, drop_kept)
    # A chores run is all walking from one NPC to the next, much of it on one map (a town, the gang
    # hall, the highland), where travel() has nothing to plan: travelling on, every walk puts the
    # Swift fusion beast on, as a trip between maps does.
    was = getattr(b, "traveling", False)
    b.traveling = True
    try:
        # (a stop time falling meanwhile waits for the chores)
        with dungeonday.armed(b), past_the_stop(b):
            _run(b, cfg, check_only, only, out, start)
    except DayOver as e:
        if not dungeonday.on(b):
            raise
        dungeonday.cut(b, e)          # (the dungeons of the run are still to do)
        out_if_inside(b)              # (the practice's room: not left running the drop time)
    finally:
        b.traveling = was
    return out


def _room_when_refused(b: Bot, cfg: dict[str, Any], drop_kept: bool = False) -> dict[str, Any]:
    """The secret room in the chores of a run refused at its start: no practice there, and not into
    it at all when the next level is near (the assistant's kills give experience, a share's too) or
    the refusal is for the drop time the player keeps (a share spends it too)."""
    if room_use(cfg) == "off":
        return cfg
    if drop_kept:
        b.log(_("secret room: left out, your drop time is down to what you save and the room spends it"))
        return without_room(cfg)
    if secretroom.level_near(b, force=True) is not None:
        b.log(_("secret room: left out, the next level is near and the assistant's kills give experience"))
        return without_room(cfg)
    if room_use(cfg) in PRACTISING:
        b.log(_("secret room: no practice in a run that isn't farming (it spends drop time and gives experience)"))
    return without_practice(cfg)


def _run(b: Bot, cfg: dict[str, Any], check_only: bool, only: Collection[str] | None,
         out: list[tuple[str, str]], start: bool) -> None:
    forget_held(b)                    # (our gang takes and loses highlands: read again for this run)
    day = turretfire.Day()            # the turrets fired this run, on construction's visits or by the chore
    fire_along = wanted(cfg, "firing") and (not only or "firing" in only)
    for chore in CHORES:
        if (only and chore not in only) or not wanted(cfg, chore):
            continue
        out.append((chore, _take_on(b, cfg, chore, check_only, start, day, fire_along)))
    if not out:
        b.log(_("no daily chores to do: turn some on in Tools, Daily chores"), speak=True)
    else:
        b.log(_("daily chores finished: {list}", list="; ".join("%s - %s" % (label(c), n) for c, n in out)),
              speak=True)


def _take_on(b: Bot, cfg: dict[str, Any], chore: str, check_only: bool, start: bool,
             day: turretfire.Day, fire_along: bool) -> str:
    """One chore of a run (_run): done unless written down already, and what came of it written
    down. What happened."""
    name = who(b)
    began = daily.game_day()      # what the chore does counts for this game day
    # firing keeps its own list of turrets fired today: one added later that day still fires
    recorded = chore != "firing" and done_for(done_today(name).get(chore), cfg, chore)
    if check_only and chore in COUNTED:      # (as many made as set, by a run cut before the mark)
        recorded = recorded or made_today(name, chore).total >= quota(cfg, chore)
    if recorded and not check_only:
        return _("already done today")
    if start and not check_only and start_tries(name, cfg, chore) >= STARTS_MOST:
        note = _("not finished after {n} tries today: left until the next game day (Tools, Daily chores tries "
                 "it now)", n=STARTS_MOST)
        b.log(_("{chore}: {note}", chore=label(chore), note=note))
        return note
    try:
        note, finished = _attempt(b, cfg, chore, check_only, day, fire_along)
    except Respawned:           # (a death is a try that didn't finish it; Stop or a lost game is none)
        if start and not check_only:
            _count_start_try(b, cfg, chore, began)
        raise
    b.close_dialogs()
    if recorded:                  # (check only: the game's menu may still offer what Start leaves)
        note = _("{note}; already done today, so Start would leave it", note=note)
    b.log(_("{chore}: {note}", chore=label(chore), note=note))
    if check_only:
        return note
    if getattr(note, "problem", False):
        b.chore_problems.append(label(chore))
    if finished:
        _write_down(b, cfg, chore, note, began)
    elif start and getattr(note, "tried", True):
        _count_start_try(b, cfg, chore, began)
    return note


def _attempt(b: Bot, cfg: dict[str, Any], chore: str, check_only: bool, day: turretfire.Day,
             fire_along: bool) -> tuple[str, bool]:
    """The chore itself: (what happened, whether it is done for the day). One that fails is told
    and the others go on."""
    try:
        if chore == "construction":
            if fire_along:
                day.before_construction(b, cfg)
            return construction(b, cfg, check_only, day.along(b, cfg, check_only) if fire_along else None)
        if chore == "firing":
            note, finished = turretfire.firing(b, cfg, check_only, day)
            wrong = any(day.results.get(n) in turretfire.AGAIN for n in turretfire.settings_of(cfg).turrets)
            return (problem(note) if wrong else note), finished
        return DO[chore](b, cfg, check_only)
    except Stopped as e:
        if b.stop_event.is_set() or getattr(e, "final", False):
            raise
        return problem(str(e)), False


def _write_down(b: Bot, cfg: dict[str, Any], chore: str, note: str, began: str) -> None:
    """The chore is done for the game day it began in. Once the day has turned nothing is written:
    that work was the old day's, and the new day's is still due."""
    if daily.game_day() != began:
        b.log(_("{chore}: a new game day began meanwhile - not written down as done", chore=label(chore)))
        return
    name = who(b)
    made = made_today(name, chore, began).total if chore in COUNTED else 0
    full = chore in COUNTED and made >= quota(cfg, chore)
    stopped: object = done_today(name, began).get(STOPPED_AT) if chore == "pet_rebirth" else None
    save_day(b, lambda: mark(name, chore, note, began, made if full else None, stopped))


# ---------------------------------------------------------------------------------------- menu helpers
def _has(b: Bot, pattern: str) -> bool:
    d = b.dialog()
    return bool(d["open"]) and b.find_entry(d.get("top"), pattern) is not None


def _texts(b: Bot, pattern: str) -> list[str]:
    """The texts of the open menu's entries that match pattern, in order."""
    d = b.dialog()
    top: dict[str, Any] = d.get("top") or {}
    rx = re.compile(pattern, re.I)
    out: list[str] = []
    rows: list[list[Any]] = top.get("rows", [])
    for row in rows:
        for e in row:
            if e:
                out += [t for t in b.entry_texts(e) if rx.search(t) and t not in out]
    return out


def _each(b: Bot, pattern: str) -> list[tuple[dict[str, Any], str]]:
    """Each of the open menu's entries that matches pattern, in order, with its matching text: two
    worded alike (two cards, two unnamed pets) are two."""
    d = b.dialog()
    rx = re.compile(pattern, re.I)
    top: dict[str, Any] = d.get("top") or {}
    rows: list[list[Any]] = top.get("rows", [])
    out: list[tuple[dict[str, Any], str]] = []
    for row in rows:
        for e in row:
            if e and (text := next((t for t in b.entry_texts(e) if rx.search(t)), None)) is not None:
                out.append((e, text))
    return out


def confirm(b: Bot) -> bool:
    """Answer the game's "are you sure?" when it asks (twice at most). True when something was
    confirmed."""
    pressed = False
    for _i in range(2):
        d = b.wait_dialog(1.0)
        if d is None or not d.get("top") or b.find_entry(d["top"], CONFIRM) is None:
            break
        pressed = b.choose(CONFIRM) is not None or pressed
    return pressed


def _arnebia(b: Bot) -> int:
    return town.counts(b).get("arnebia", 0)


def said_mark(b: Bot) -> int:
    """The agent's clock now (ms), to read what the game says after an action."""
    try:
        return int(b.a.json("said 0").get("now", 0))
    except Exception:              # an agent that can't say: nothing heard, never a crash
        return 0


def said_since(b: Bot, since: int) -> list[str]:
    """What the game said (IN op=60) after since: refusals such as "already donated today"."""
    try:
        lines: list[dict[str, Any]] = b.a.json("said %d" % since).get("said", [])
    except Exception:
        return []
    return [str(s.get("text") or "").strip() for s in lines if s.get("text")]


def _talk(b: Bot, npc: str, cell: tuple[float, float] | None = None) -> None:
    if not b.talk(npc, cell):
        raise Stopped(_("couldn't talk to {npc}", npc=npc))
    b.wait_dialog(3.0)


def _by_the_guard(b: Bot) -> bool:
    """From the outer hall, through the Inner hall Guard. True once the hall can be walked in; False
    (nothing lost) when we aren't there, or it isn't our gang's and the guard turns us away."""
    if not (crafting.in_gang(b) and crafting.reachable_cell(b, HALL_GUARD[1])) or crafting.not_ours(b):
        return False                   # (another gang's base, allies' too: its inner hall is for its members)
    b.close_dialogs()
    if not b.talk(*HALL_GUARD):
        return False
    b.wait_dialog(3.0)
    since = said_mark(b)
    if b.choose(r"enter\s+inner\s+hall") is None:
        b.close_dialogs()
        return False
    clock = clock_for(b)
    end = clock.time() + HALL_WAIT
    while not crafting.reachable_cell(b, HEAD[1]):
        if clock.time() >= end or any(NO_ENTRY.search(s) for s in said_since(b, since)):
            b.close_dialogs()          # ("No Entry": not our gang's base, said at once)
            return False
        b.sleep(0.25)
    crafting.note_own(b)               # only our own gang's inner hall lets us in
    return True


def inner_hall(b: Bot) -> None:
    """Into our gang base's inner hall (Head of inner hall, Guru Elder, the construction posts):
    by the guard at its door from the outer hall, else through the nearest Gang Entrance."""
    no_hall = _("the Gang Entrance has no way into a gang's inner hall - is this character in a gang?")
    if crafting.is_gangless(b):
        raise Stopped(no_hall)
    if b.map_id() == HIGHLAND_MAP:
        _out_of_highland(b)                      # (a run stopped in there: the atlas has no way out)
    if crafting.in_gang(b) and crafting.reachable_cell(b, HEAD[1]):
        crafting.note_own(b)                     # (an inner hall is only ever our own gang's)
        return
    if _by_the_guard(b):
        return
    b.close_dialogs()
    why = no_hall
    for attempt in range(1, crafting.ENTRANCE_TRIES + 1):
        # an NPC's menu that didn't come once came at the next ask in the arnebia transfer: the
        # Gang Entrance is asked again, ENTRANCE_TRIES times in all, before the hall is given up
        town.visit(b, "gang_entrance")
        mid = b.map_id()
        menu_up = bool(b.dialog().get("open"))
        if b.choose(r"inner\s+hall") is None:
            why = no_hall
            if menu_up:
                break                            # the menu was there without the way in: final
        else:
            confirm(b)
            if crafting.left_map(b, mid) and crafting.in_gang(b):
                crafting.note_own(b)
                return
            why = _("couldn't get into the gang's inner hall")
        b.close_dialogs()
        if b.map_id() != mid:                    # in (or elsewhere) after all: never walk out again
            if crafting.in_gang(b):
                crafting.note_own(b)
                return
            break
        if attempt < crafting.ENTRANCE_TRIES:
            b.log(_("the Gang Entrance didn't let us in - asking once more"))
            b.sleep(crafting.ENTRANCE_RETRY_GAP)
    raise Stopped(why)


def _out_of_highland(b: Bot) -> None:
    """Out of a highland by its Teleportation circle; when that doesn't work, the ordinary way to the
    hall is still tried."""
    try:
        leave_highland(b)
    except Stopped as e:
        if b.stop_event.is_set() or getattr(e, "final", False):
            raise


def _in_the_hall(mid: int, cell: tuple[int, int]) -> bool:
    """cell is in a gang base's inner hall: it and the Head of the hall can walk to each other (the
    outer hall can be walked to from the hall, but not back)."""
    if not crafting.gang_map(mid):
        return False
    head = (int(HEAD[1][0]), int(HEAD[1][1]))
    try:
        return crafting.walks_between(mid, head, cell) and crafting.walks_between(mid, cell, head)
    except (OSError, ValueError, KeyError, IndexError):
        return False                  # no map data: an ordinary trip


def _into_start_base(b: Bot, gang: str | None) -> bool:
    """Into the outer hall of the gang base a run started in: an ally's or another gang's (players go
    there to craft, fish, mine or garden) by its name at the Gang Entrance, our own by our way in.
    Our own gang not known yet: ours first, and the named one when ours turns out to be another."""
    mine = crafting.own_gang(b)
    if gang and ((mine and not crafting.same_name(gang, mine)) or crafting.is_gangless(b)):
        return crafting.enter_gang(b, gang)    # (a character in no gang has no way in of its own)
    if not crafting.enter_gang(b):
        return False
    here = crafting.base_gang(b)
    if gang and here and not crafting.same_name(here, gang):
        return crafting.enter_gang(b, gang)
    return True


def back_to_gang_base(b: Bot, mid: int, cell: tuple[int, int], name: str | None) -> bool:
    """A run that started in a gang base and can't walk back to that spot (it left the base, or the
    hall's one-way door is in the way): the way in is the hall's guard or the Gang Entrance - to our
    own gang's halls, or by the name the base had ("Disorder Guild encampment") to an ally's or
    another gang's outer hall. True when this was that case, however it went (what went wrong is
    said, and the character stays where it is); False for any other place, which the ordinary trip
    handles. name: the base's name when the run started, so another gang's is not taken for it."""
    if not crafting.gang_map(mid):
        return False
    if b.map_id() == mid and crafting.reachable_cell(b, cell):
        # the same map is the same style of base only: the start's gang, when its name tells, must be this one
        start, here = crafting.camp_gang(name), crafting.base_gang(b)
        if not (start and here) or crafting.same_name(start, here):
            return False
    b.log(_("going back to where the run started in the gang's base"))
    try:
        if _in_the_hall(mid, cell):
            inner_hall(b)              # (an inner hall is only ever our own gang's)
        elif not _into_start_base(b, crafting.camp_gang(name)):
            raise Stopped(_("the Gang Entrance didn't let us in"))
    except Stopped as e:
        if (b.stop_event.is_set() or isinstance(e, (GameLost, WrongCharacter)) or getattr(e, "stuck_in_zone", False)
                or getattr(e, "gear_broken", False)):
            # Stop, the game gone, another character in it, stuck in a danger zone, or gear nothing can
            # mend: no "staying here"
            raise
        b.close_dialogs()
        b.log(_("couldn't get back into the gang's base ({why}) - staying here", why=e), speak=True)
        return True
    place: dict[str, Any] = b.snap().get("map") or {}
    now = str(place.get("name") or "")
    if b.map_id() != mid or (name and now and now != name):
        b.log(_("the Gang Entrance led to {now}, not {was} - staying here", now=now or atlas.label(b.map_id()),
                was=name or atlas.label(mid)), speak=True)
        return True
    b.travel(mid, cell)
    return True


# ---------------------------------------------------------------------------------------- the chores
def _bank_menu(b: Bot) -> str:
    """The menu of the nearest bank's receptionist, asked for 3 times in all: "" once it is up, else
    why not (another window is no bank's menu)."""
    for ask in range(town.SECTION_ASKS):
        if ask:
            b.log(_("the {what}'s menu didn't come - asking once more", what="Bank"))
            b.close_dialogs()
            b.sleep(town.SECTION_ASK_GAP)
        try:
            town.visit(b, "bank")
        except Stopped as e:
            if b.stop_event.is_set() or getattr(e, "final", False):
                raise
            return str(e)              # (what was collected before is still reported)
        b.wait_dialog(3.0)
        if _has(b, BANK_MENU):
            return ""
    return _("the bank's menu didn't come")


def _money(b: Bot) -> dict[str, int] | None:
    """The arnebia, gold coins and diamonds in the bag; None when the bag can't be read."""
    for _try in range(3):
        got = transactions.read(b)
        if got is not None:
            return {name: n for name, n in got.items() if name in ("arnebia", "gold coin") or "diamond" in name}
        b.sleep(0.25)
    return None


def _came(before: dict[str, int] | None, now: dict[str, int] | None) -> dict[str, int]:
    if before is None or now is None:
        return {}
    return {name: n - before.get(name, 0) for name, n in now.items() if n > before.get(name, 0)}


def _money_text(came: dict[str, int]) -> str:
    return ", ".join(_("+{n} arnebia", n=n) if name == "arnebia" else
                     _("+{n} gold coins", n=n) if name == "gold coin" else "+%d %s" % (n, name)
                     for name, n in sorted(came.items()))


def _bank_answer(b: Bot, before: dict[str, int] | None, since: int) -> tuple[dict[str, int], list[str]]:
    """What came of a press at the bank: the money that reached the bag within REWARD_WAIT, and what
    the game said."""
    end = b.clock.time() + REWARD_WAIT
    came = _came(before, _money(b))
    while not came and b.clock.time() < end:
        b.sleep(0.25)
        came = _came(before, _money(b))
    if came:
        b.sleep(0.5)                   # (the coins and the arnebia can come one after the other)
        came = _came(before, _money(b)) or came
    return came, said_since(b, since)


def _deposit(b: Bot) -> tuple[str, bool]:
    """Press "get deposit income": (what came of it, whether the game answered)."""
    empty = NO_DEPOSIT.search(town.menu_text(b)) is not None
    before, since = _money(b), said_mark(b)
    if b.choose(DEPOSIT) is None:
        return problem(_("the deposit income couldn't be chosen")), False
    confirm(b)
    came, heard = _bank_answer(b, before, since)
    if came:
        return _("collected the deposit income: {what}", what=_money_text(came)), True
    if heard:
        line = _("no deposit income came in: {why}", why="; ".join(heard))
        nothing = empty or any(NOTHING_MORE.search(s) for s in heard)
        return (line if nothing else problem(line)), nothing
    if empty:
        return _("no deposit in the bank, so no deposit income"), True
    if before is None:
        return problem(_("the bag couldn't be read, so what came in isn't known")), False
    return _("no deposit income came in, and the game said nothing"), False


def _value_page(b: Bot, final: Callable[[], bool] | None = None) -> str:
    """The Value Product page, from the bank's menu that is up: "" once it is open. A question in its
    place (a team invite, say) is not the page."""
    opened = town.open_section_asked(b, VALUE_PRODUCT, lambda: _bank_menu(b), "Value Product", final=final)
    if opened == town.SECTION_OPENED and (_has(b, GET_INCOME) or not _has(b, CONFIRM)):
        return ""
    return _("the Value Product list didn't come")


def _cards(b: Bot) -> list[str]:
    """Each card's "get income" on the open page, as the game's command for it tells them apart ("" when
    it gives none)."""
    return [str(e.get("cmd") or "") for e, _text in _each(b, GET_INCOME)]


def _card_at(now: list[str], first: list[str], k: int) -> int:
    """Where the k-th card of the first look is on the page now, -1 when it can't be there."""
    if first[k] and first.count(first[k]) == 1 and now.count(first[k]) == 1:
        return now.index(first[k])
    at = k - max(0, len(first) - len(now))      # (cards collected before it may be off the page)
    return at if 0 <= at < len(now) else -1


def _card_income(b: Bot, at: int) -> tuple[dict[str, int], list[str]] | None:
    """Press the "get income" of the card at place `at` (_bank_answer), None when it couldn't be chosen."""
    before, since = _money(b), said_mark(b)
    if at < 0 or (b.choose(GET_INCOME, nth=at) if at else b.choose(GET_INCOME)) is None:
        return None
    confirm(b)
    return _bank_answer(b, before, since)


def _value_products(b: Bot, check_only: bool) -> tuple[list[str], bool]:
    """Each Value Product card's daily income: (what to say, whether the game answered for every card)."""
    since = said_mark(b)

    def no_card() -> list[str]:
        return [s for s in said_since(b, since) if NO_CARD.search(s)]
    if why := _value_page(b, lambda: bool(no_card())):
        heard = no_card()
        return (heard, True) if heard else ([problem(why)], False)
    first = _cards(b)
    if check_only:
        return ([_("Value Product incomes on the menu: {n}", n=len(first))] if first else []), True
    total: dict[str, int] = {}
    collected = taken = 0
    missed: list[str] = []             # for each card the game didn't answer for: why
    cut = ""                           # the bank or its page didn't come back
    for k in range(len(first)):
        if k:                          # each income closes the page: from the bank again
            b.close_dialogs()
            cut = _bank_menu(b) or _value_page(b)
            if cut:
                break
        got = _card_income(b, _card_at(_cards(b), first, k))
        if got is None:
            missed.append(problem(_("its entry couldn't be chosen")))
        elif got[0]:
            collected += 1
            for name, n in got[0].items():
                total[name] = total.get(name, 0) + n
        elif any(NOTHING_MORE.search(s) for s in got[1]):
            taken += 1                 # "You have gotten the income of this value product today"
        else:
            missed.append(problem("; ".join(got[1])) if got[1] else _("no answer from the game"))
    lines: list[str] = []
    if collected:
        lines.append(_("Value Product incomes collected: {n} ({what})", n=collected, what=_money_text(total)))
    if taken:
        lines.append(_("Value Product incomes already collected today: {n}", n=taken))
    if missed:
        line = _("Value Product incomes not collected: {n} ({why})", n=len(missed),
                 why="; ".join(dict.fromkeys(missed)))
        lines.append(problem(line) if any(getattr(m, "problem", False) for m in missed) else line)
    if cut:
        lines.append(problem(cut))
    return lines, not (missed or cut)


def bank(b: Bot, cfg: dict[str, Any], check_only: bool) -> tuple[str, bool]:
    """The deposit income, then each Value Product card's daily income, at the nearest bank. Done only
    when the bank's menu was seen and the game answered each thing asked for: money that reached the
    bag, or its words that there is nothing more."""
    if why := _bank_menu(b):
        return problem(why), False
    got: list[str] = []
    answered = True
    if _has(b, DEPOSIT):
        if check_only:
            got.append(_("the bank offers the deposit income"))
        else:
            line, answered = _deposit(b)
            got.append(line)
            b.close_dialogs()
            if why := _bank_menu(b):
                return problem("; ".join((*got, why))), False
    if _has(b, VALUE_PRODUCT):
        lines, ok = _value_products(b, check_only)
        got += lines
        answered = answered and ok
    note = "; ".join(got) or _("nothing to collect today")
    if any(getattr(line, "problem", False) for line in got):
        note = problem(note)
    return note, answered and not check_only


def _one_bounty(b: Bot, npc: str, check_only: bool) -> str:
    """At an officer whose menu is open: ask for what he pays. What came of it, in the game's words."""
    b.wait_dialog(3.0)
    if not _has(b, BOUNTY):
        return _("{npc} offers no hunting bounty", npc=npc)
    if check_only:
        return _("{npc} can pay hunting bounties", npc=npc)
    before = _arnebia(b)
    t0 = said_mark(b)
    b.choose(BOUNTY)
    confirm(b)
    for _i in range(10):
        d = b.wait_dialog(1.0)
        if d is None or not d.get("top") or b.find_entry(d["top"], BOUNTY_ROW) is None:
            break
        b.choose(BOUNTY_ROW)
        confirm(b)
    b.sleep(1.0)
    got = _arnebia(b) - before
    parts = [_("+{n} arnebia", n=got)] if got > 0 else []
    parts += said_since(b, t0)
    return _("{npc}: {what}", npc=npc, what="; ".join(parts) or _("no answer from the game"))


def collect_bounties(b: Bot, cfg: dict[str, Any], check_only: bool = False) -> list[str]:
    """Tools, Hunting bounties: the officers the player ticked, nearest first. Each pays for bosses
    of his own, so one that can't be reached doesn't end the round. What each said."""
    wanted_names = [n for n in BOUNTY_OFFICERS if n in (cfg.get("bounty_officers") or [])]
    if not wanted_names:
        raise Stopped(_("choose the officers first: Tools, Hunting bounties"), final=True)
    officers = [knowledge.describe_npc(n) for n in wanted_names]
    left: list[town.Npc] = [(o["map"], o["name"], o["x"], o["y"]) for o in officers if o]
    notes: list[str] = []
    while left:
        target = town.nearest(b, "bounty officer", left)
        if target is None:
            notes.append(_("none of the {n} places that could do it can be reached from {map}",
                           n=len(left), map=atlas.label(b.map_id())))
            break
        left.remove(target)
        try:
            npc = town.visit(b, "bounty officer", candidates=[target])
            notes.append(_one_bounty(b, npc, check_only))
        except Stopped as e:
            if b.stop_event.is_set() or getattr(e, "final", False):
                raise
            notes.append(str(e))
        finally:
            b.close_dialogs()
        b.log(notes[-1])
    b.log(_("hunting bounties: {list}", list="; ".join(notes)), speak=True)
    return notes


def _assets(b: Bot) -> int | None:
    """The pet's assets as the open page says; None when they can't be read (a number written any
    other way, "1,234" say, is not read as its first digits)."""
    m = re.search(r"Current assets\s+(\d+)(?!\d|[.,]\d|\s\d{3}(?!\d))", town.menu_text(b))
    return int(m.group(1)) if m else None


def _shown(assets: int | None) -> object:
    return _("not read") if assets is None else assets


def _words(text: str) -> str:
    return " ".join(text.split()).lower()


def pet_rank(entry: str, pet: str) -> int | None:
    """How well the Pet Trainer's "Pixie>><< mimi" answers the pet the player chose: 0 its full name
    ("Pixie mimi"; an unnamed pet's is its kind), 1 its full name as the character scan has it, 2 the
    name the player gave it, 3 its kind, SHORT_KIND an unnamed pet's shortened kind; None when it
    doesn't. The pet panel, and so the scan, shortens some kinds: the trainer's "Wild Eagle>><< max"
    is the scan's "Eagle max" (the given name the same, every other word of the choice one of the
    kind's), and an unnamed Wild Eagle is its "Eagle"."""
    kind, _sep, given = entry.partition(">><<")
    kind, given, pet = _words(kind), _words(given), _words(pet)
    if not pet:
        return None
    if pet == (kind + " " + given).strip():
        return 0
    words, own = pet.split(), given.split()
    rest = words[:-len(own)] if own and words[-len(own):] == own else []
    if rest and all(w in kind.split() for w in rest):
        return 1
    if pet == given:
        return 2
    if pet == kind:
        return 3
    return SHORT_KIND if not own and all(w in kind.split() for w in words) else None


def pick_pet(entries: Iterable[str], pet: str, scanned: Iterable[str] = ()) -> tuple[str | None, int, int]:
    """The entry of the Pet Trainer's list to rebirth - the best answer to the choice, the first of
    those -, how many answer it as well, and how many could be meant by it (a kind, whole or
    shortened, can name several pets). A shortened kind that two kinds answer picks none.
    scanned: the pets' names as the character scan has them. A choice among them was picked in the
    list, which writes each pet one way: the pets written so are meant, whatever else they answer."""
    ranked = [(rank, e) for e in entries if (rank := pet_rank(e, pet)) is not None]
    if not ranked:
        return None, 0, 0
    names = {_words(n) for n in scanned}
    if _words(pet) in names:
        # picked in the list: the pets the scan writes exactly so (a full name, or an unnamed one's
        # shortened kind) are meant, not every pet of that kind or given name
        written = [e for rank, e in ranked if rank <= 1 or rank == SHORT_KIND]
        # ... and not one the list writes another way, in a row of its own (an Ice Tiger beside the
        # "Tiger" picked)
        others = names - {_words(pet)}
        written = [e for e in written if _words(_pet_name(e)) not in others]
        if written:
            return written[0], len(written), len(written)
    best = min(rank for rank, _e in ranked)
    found = [e for rank, e in ranked if rank == best]
    if best == SHORT_KIND and len({_words(e) for e in found}) > 1:
        return None, len(found), len(found)     # (two kinds: neither is the one meant)
    return found[0], len(found), len(ranked) if best >= 3 else len(found)


def _pet_name(entry: str) -> str:
    return " ".join(entry.replace(">><<", " ").split())


def _trainer(b: Bot) -> None:
    b.close_dialogs()
    town.visit(b, "pet_trainer")
    b.wait_dialog(3.0)


def _pet_list(b: Bot) -> None:
    _trainer(b)
    town.open_section(b, r"^\s*Get Rebirth")


def _free_left(b: Bot) -> int | None:
    """The free rebirths the open pet page says are left today: 0 when only the one for diamonds is offered,
    None when this is no pet page."""
    for _entry, text in _each(b, FREE_REBIRTH):
        if m := re.search(FREE_REBIRTH, text, re.I):
            return int(m.group(1))
    return 0 if _has(b, FEE_REBIRTH) else None


def _pet_page(b: Bot, pet: str) -> tuple[str | None, str]:
    """Open the chosen pet's rebirth page at the trainer: (why it isn't up, None when it is; the name
    of the pet taken). A rebirth can't be undone: none is taken when more than one pet answers the
    choice. A list or a page that doesn't come is asked for again (town.open_section_asked)."""
    _trainer(b)
    opened = town.open_section_asked(b, r"^\s*Get Rebirth", lambda: _trainer(b), "Pet Trainer")
    if opened == town.SECTION_ABSENT:
        return _("the Pet Trainer offers no rebirth"), ""
    listed = [text for _entry, text in _each(b, r">><<")] if opened == town.SECTION_OPENED else []
    if not listed:
        return _("the Pet Trainer's list of pets didn't come"), ""
    scan: dict[str, Any] = b.p.get("scan") or {}
    scanned: list[str] = list(scan.get("pets") or [])
    entry, _alike, could = pick_pet(listed, pet, scanned)
    pets = ", ".join(dict.fromkeys(_pet_name(t) for t in listed))
    if could > 1:
        return _("{n} pets answer to \"{pet}\": none rebirthed. Name the pet in the game, or type its full name "
                 "in Daily chores (pets: {pets})", n=could, pet=pet, pets=pets), ""
    if entry is None:
        return _("no pet called {pet} (pets: {pets})", pet=pet, pets=pets), ""
    name = _pet_name(entry)
    chosen = r"^\s*%s\s*$" % re.escape(entry)
    if (town.open_section_asked(b, chosen, lambda: _pet_list(b), "Pet Trainer") != town.SECTION_OPENED
            or _free_left(b) is None):
        return _("{pet}'s rebirth page didn't come", pet=name), ""
    return None, name


def _pet_page_after(b: Bot, pet: str) -> str | None:
    """The pet's page again, to see what a press did: why not when it can't be had, so that what was
    made before is still reported."""
    try:
        return _pet_page(b, pet)[0]
    except Stopped as e:
        if b.stop_event.is_set() or getattr(e, "final", False):
            raise
        return str(e)


def _held_back(name: str, assets: int | None, stop: int) -> str:
    """Why a pet with these assets isn't rebirthed, with the value set to stop at (0: none), or ""."""
    if not stop:
        return ""
    if assets is None:
        return _("{pet}: assets not read: no rebirth (your value to stop at: {stop})", pet=name, stop=stop)
    if assets >= stop:
        return _("{pet}: assets {assets}, at your value of {stop} or more: no rebirth", pet=name, assets=assets,
                 stop=stop)
    return ""


def _stopped_at(b: Bot, pet: str, assets: int | None) -> None:
    """Keep with the day's list why the rebirths ended, for the chore's mark (done_for); None: forget it."""
    name = who(b)
    got = None if assets is None else {"pet": pet, "assets": assets}
    if got is None and done_today(name).get(STOPPED_AT) is None:
        return
    save_day(b, lambda: put(name, STOPPED_AT, got))


def _rebirths(b: Bot, pet: str, name: str, most: int, left: int, stop: int = 0) -> tuple[int, int | None, str]:
    """Up to `most` free rebirths of the pet whose page is open, which says `left` free ones remain.
    Each closes the menu, and counts only once the page, opened again, says fewer are left. None is
    pressed once the assets reach `stop` or can't be read (_held_back). (how many were made, the
    assets on the last page - None when it couldn't be seen, why it stopped short, else "")."""
    n = 0
    assets = _assets(b)
    while n < most and left > 0:
        if held := _held_back(name, assets, stop):
            return n, assets, held
        day, since = daily.game_day(), said_mark(b)
        with _counted_if_cut(b, "pet_rebirth", day):      # (a re-roll can't be undone: never one too many)
            if b.choose(FREE_REBIRTH) is None:
                return n, assets, _("the rebirth couldn't be chosen")
            confirm(b)
            b.sleep(0.6)
            why = _pet_page_after(b, pet)
        if why is None and daily.game_day() != day:
            why = _("a new game day began meanwhile")     # (the page's count is the new day's now)
        if why is not None:
            note_made(b, "pet_rebirth", day)              # (pressed: taken as made)
            return n, None, _("a rebirth of {pet} was pressed but couldn't be checked: {why}", pet=name, why=why)
        now = _free_left(b)
        assets = _assets(b)
        if now is None or now >= left:
            heard = "; ".join(said_since(b, since)) or _("no answer from the game")
            return n, assets, _("the game didn't make the rebirth of {pet}: {why}", pet=name, why=heard)
        note_made(b, "pet_rebirth", day)
        n, left = n + 1, now
    return n, assets, ""


def _used_up(pet: str, n: int) -> str:
    """The number set is reached without a press now: by an earlier run today, or one cut short."""
    return _("{pet}: nothing rebirthed now - free rebirths already used today: {n}", pet=pet, n=n)


def pet_rebirth(b: Bot, cfg: dict[str, Any], check_only: bool) -> tuple[str, bool]:
    """The day's free rebirths of the pet the player chose (pet_rank): as many as set, those the
    bot made or had pressed today counted, while the pet's page offers a free one and its assets are
    under the value set to stop at. A rebirth closes the trainer's menu, so each one starts from the
    trainer again."""
    pet = (cfg.get("pet") or "").strip()
    want = quota(cfg, "pet_rebirth")
    made = 0 if check_only else made_today(who(b), "pet_rebirth").n
    if not check_only:
        _stopped_at(b, pet, None)
    if made and made >= want:
        return _used_up(pet, made), True
    stop = rebirth_stop(cfg)
    if stop is None:
        return untried(_("{pet}: no rebirth, the assets to stop at can't be read: set them again in Daily chores",
                         pet=pet), wrong=True), False
    why, name = _pet_page(b, pet)
    if why is not None:
        return problem(why), False
    left = _free_left(b) or 0
    before = _assets(b)
    held = _held_back(name, before, stop)
    if check_only:
        free = _texts(b, FREE_REBIRTH)
        note = _("{pet}: assets {assets}; {free}", pet=name, assets=_shown(before),
                 free=free[0] if left else _("no free rebirth left today"))
        return (held or note), False
    if not left:
        return _("{pet}: no free rebirth left today", pet=name), True
    if made >= want:
        return _used_up(name, made), True
    if held:
        _stopped_at(b, pet, before)
        return (held, True) if before is not None else (problem(held), False)
    n, after, why = _rebirths(b, pet, name, want - made, left, stop)
    if why and not n:
        return problem(why), False
    note = _("{pet}: free rebirths used: {n}, assets {before} -> {after}", pet=name, n=n, before=_shown(before),
             after=_shown(after))
    if not why:
        return note, True
    reached = after is not None and why == _held_back(name, after, stop)
    if reached:
        _stopped_at(b, pet, after)
    note = "; ".join((note, why))
    return (note if reached else problem(note)), reached


def _new_member(lines: Iterable[str]) -> bool:
    """The game's answer on the day a character joins a gang: no donating, no building."""
    return any(NEW_MEMBER.search(s) for s in lines)


def _shown_or_said(b: Bot, since: int) -> list[str]:
    """What the open menu shows and what the game said after since: an answer can come either way."""
    return [town.menu_text(b), *said_since(b, since)]


def _donation_answer(lines: Iterable[str]) -> str | None:
    """The game's answer in words when it offers no donation, or None."""
    said = list(lines)
    if _new_member(said):
        return _("you joined the gang today: the game allows no donation until tomorrow")
    if any(re.search(r"already donated", s, re.I) for s in said):
        return _("already donated today")
    return None


def _donation_list(b: Bot, pattern: str) -> tuple[str, bool] | None:
    """The Head of the inner hall's list of donations, with the chosen one on it: None once it is up,
    else (what to say, done for the day). Done only on the game's words: the list offers the amounts
    after a donation too, so one that lacks ours says nothing about today's."""
    _talk(b, *HEAD)
    t0 = said_mark(b)
    opened = town.open_section_asked(b, r"^\s*Donation", lambda: _talk(b, *HEAD), HEAD[0],
                                     final=lambda: _donation_answer(said_since(b, t0)) is not None)
    if opened != town.SECTION_OPENED:
        if answer := _donation_answer(said_since(b, t0)):
            return answer, True
        if opened == town.SECTION_ABSENT:
            return problem(_("the Head of the inner hall offers no donation")), False
        return problem(_("the Head of the inner hall's donation list didn't come")), False
    if _has(b, pattern):
        return None
    b.sleep(ANSWER_WAIT)
    if answer := _donation_answer(_shown_or_said(b, t0)):
        return answer, True
    return problem(_("the chosen donation isn't offered now")), False


def _donation_result(b: Bot, since: int, cost: int, before: int | None, what: str) -> tuple[str, bool] | None:
    """What came of the donation chosen, within REWARD_WAIT: the game's thanks or its reason for
    taking none today, or the arnebia gone from the bag. None when neither came."""
    end = b.clock.time() + REWARD_WAIT
    while True:
        heard = said_since(b, since)
        if answer := _donation_answer(heard):
            return answer, True
        now = _arnebia_in(b)
        gone = cost and before is not None and now is not None and before - now >= cost
        if gone or any(THANKS.search(s) for s in heard):
            return _("done: {what}", what=what), True
        if b.clock.time() >= end:
            return None
        b.sleep(0.25)


def _donate(b: Bot, pattern: str, cost: int, what: str) -> tuple[str, bool]:
    """Choose the donation and confirm it. A confirmation that doesn't come is asked for again, 3 asks
    in all; once confirmed it is not pressed a second time. Without the game's answer it stays due."""
    heard: list[str] = []
    for ask in range(town.SECTION_ASKS):
        if ask:
            b.log(_("the donation's confirmation didn't come - asking once more"))
            b.close_dialogs()
            b.sleep(town.SECTION_ASK_GAP)
            if other := _donation_list(b, pattern):
                return other
        before, since = _arnebia_in(b), said_mark(b)
        confirmed = b.choose(pattern) is not None and confirm(b)
        if result := _donation_result(b, since, cost, before, what):
            return result
        heard = said_since(b, since)
        if confirmed or any(REFUSED.search(s) for s in heard):
            break
    return problem(_("the donation couldn't be confirmed: {why}",
                     why="; ".join(heard) or _("no answer from the game"))), False


def donation(b: Bot, cfg: dict[str, Any], check_only: bool) -> tuple[str, bool]:
    """The once-a-day gang donation the player chose, never below the arnebia reserve."""
    kind = cfg.get("donation", "off")
    pattern, cost = DONATIONS[kind]
    short = _("not enough arnebia above your reserve for a {n} arnebia donation", n=cost)
    if cost and not check_only and crafting.spare_arnebia(b) < cost:
        return untried(short), False         # (nothing walked to: not one of the day's tries)
    inner_hall(b)
    if other := _donation_list(b, pattern):
        return other
    what = re.sub(r"(?i)^\s*are you sure you want to\s*|\?\s*$", "", _texts(b, pattern)[0])
    if check_only:            # (read first: the reserve would stop Start, "already donated" wouldn't show)
        return (short if cost and crafting.spare_arnebia(b) < cost else _("would {what}", what=what)), False
    return _donate(b, pattern, cost, what)


REFUSED = re.compile(r"not enough|can'?t|cannot|already|no more|limit|today|insufficient|closed", re.I)
REWARD_WAIT = 3.0               # the reward's arnebia comes about a second after the choice


def reward(b: Bot) -> int | None:
    """The arnebia one build or repair here pays, as the open menu says ("... 6000 Arnebia")."""
    m = REWARD.search(town.menu_text(b))
    return int(m.group(1)) if m else None


def _arnebia_in(b: Bot) -> int | None:
    """The arnebia in the bag; None when the bag can't be read (an unread bag is not an empty one:
    what it held before would then seem to have left, or all of it to have come in)."""
    got = _money(b)
    return None if got is None else got.get("arnebia", 0)


def _reward_came(b: Bot, before: int | None, since: int | None = None) -> bool:
    """The arnebia came in (within REWARD_WAIT). since: "You have fed today" said after it ends the
    wait at once; any other line could be about something else, so the arnebia is still waited for."""
    end = b.clock.time() + REWARD_WAIT
    while True:
        now = _arnebia_in(b)
        if before is not None and now is not None and now > before:
            return True
        if b.clock.time() >= end or (since is not None and any(FED_TODAY.search(s) for s in said_since(b, since))):
            return False
        b.sleep(0.25)


Place = tuple[str, tuple[float, float] | None, tuple[float, float] | None]     # (name, where, stand)


@dataclass
class _Builds:
    """How a day's construction is going, over every place it goes to."""
    want: int
    built: int = 0
    used: int = 0                 # builds the game says were already made here today
    can: str = ""                 # check only: the first place that would take a build
    over: str = ""                # TWICE_MADE or JOINED: the game will take no more today
    places: list[str] = field(default_factory=list[str])
    took: set[str] = field(default_factory=set[str])    # one build a day each, in any highland
    trouble: list[str] = field(default_factory=list[str])    # what didn't answer, refused or failed
    shut: set[int] = field(default_factory=set[int])         # highlands that didn't let us in this run

    @property
    def finished(self) -> bool:
        return bool(self.over or self.can) or self.built + self.used >= self.want


def _build_answer(lines: Iterable[str]) -> str:
    """What the game's words mean for building: TWICE_MADE, JOINED, MADE_TODAY, CLOSED, or "" (none)."""
    said = list(lines)
    for rx, answer in ((TWICE, TWICE_MADE), (NEW_MEMBER, JOINED), (ALREADY, MADE_TODAY), (POSTS_CLOSED, CLOSED)):
        if any(rx.search(s) for s in said):
            return answer
    return ""


def _completeness(text: str) -> float | None:
    """How complete the menu says this place is, in percent."""
    m = COMPLETE.search(text)
    return float(m.group(1)) if m else None


def _is_complete(text: str) -> bool:
    """The menu says this place stands at 100%: nothing to build or repair on it."""
    percent = _completeness(text)
    return percent is not None and percent >= 100


def _trouble(b: Bot, trouble: list[str], line: str) -> None:
    """A place that didn't answer or refused: said, and the chore stays due."""
    b.log(line)
    if line not in trouble:
        trouble.append(line)


def _ask_place(b: Bot, place: Place, since: int) -> tuple[bool, str]:
    """Talk to a construction place and leave up what it shows: (whether it answered with a menu,
    what the game's words mean: _build_answer)."""
    name, cell, stand = place
    talked = b.talk(name, cell, stand)
    if talked:
        b.wait_dialog(3.0)
    answer = _build_answer(_shown_or_said(b, since))
    if not answer and not _has(b, BUILD):
        b.sleep(ANSWER_WAIT)                # a refusal can come just after the menu
        answer = _build_answer(_shown_or_said(b, since))
    return talked, answer


def _nothing_offered(b: Bot, trouble: list[str], name: str, talked: bool, complete: bool,
                     heard: list[str]) -> None:
    """A place that offers no build and gave no known answer: said, and construction stays due,
    unless it stands at 100%."""
    refused = [s for s in heard if REFUSED.search(s)]
    if refused:
        _trouble(b, trouble, _("the {post}: {what}", post=name, what="; ".join(refused)))
    elif not talked:
        _trouble(b, trouble, _("the {post} didn't answer", post=name))
    elif not complete:
        _trouble(b, trouble, _("the {post}: {what}", post=name,
                               what="; ".join(heard) or _("it offers nothing to build or repair")))


def _build_at(b: Bot, place: Place, check_only: bool, trouble: list[str], even_complete: bool = False) -> str:
    """One build (or repair) at one place. BUILT (check only: it would be), MADE_TODAY, TWICE_MADE,
    JOINED, CLOSED, or NOTHING; a place that didn't answer or refused is added to trouble. Building
    costs nothing - it pays."""
    name, _cell, stand = place
    if stand is not None:
        b.walk_to(stand)
    t0 = said_mark(b)
    talked, answer = _ask_place(b, place, t0)
    text = town.menu_text(b)
    if not answer and not even_complete and _is_complete(text):
        b.log(_("the {post} is at 100%: leaving it for now", post=name))
        b.close_dialogs()
        return NOTHING
    if answer or not _has(b, BUILD):
        b.close_dialogs()
        if not answer:
            _nothing_offered(b, trouble, name, talked, _is_complete(text), said_since(b, t0))
        return answer or NOTHING
    if check_only:
        b.close_dialogs()
        return BUILT
    return _press_build(b, place, trouble, t0)


def _press_build(b: Bot, place: Place, trouble: list[str], since: int) -> str:
    """Choose build (or repair) in the place's open menu (_build_at's answers). Counted as built only
    on the arnebia it pays, or on the game saying so."""
    name = place[0]
    pays = reward(b)
    before = _arnebia_in(b)
    shows = bool(pays) and before is not None            # the arnebia will tell
    day = daily.game_day()
    with _counted_if_cut(b, "construction", day, name):
        chosen = b.choose(BUILD) is not None
        confirm(b)
        if shows:
            got = _reward_came(b, before)
        else:
            b.sleep(1.5)                       # time for a refusal to be said
            got = False
        b.close_dialogs()
        heard = said_since(b, since)
        answer = _build_answer(heard)
        refused = [s for s in heard if REFUSED.search(s)]
        if chosen and not shows and not answer and not refused:
            answer = _ask_until_built(b, place)
            if answer == BUILT:
                got, answer = True, ""
    if answer in (TWICE_MADE, JOINED) or (answer and not got):
        return answer
    if not got:                             # no reward and no word: not known to be built
        said = "; ".join(refused or heard)
        _trouble(b, trouble, _("the {post}: {what}", post=name, what=said) if said else
                 _("no reward came from the {post}", post=name) if shows else
                 _("the build at the {post} couldn't be confirmed", post=name))
        return NOTHING
    note_made(b, "construction", day, name)
    b.log(_("built at the {post}", post=name))
    return BUILT


def _ask_until_built(b: Bot, place: Place) -> str:
    """A build no arnebia can show (a place that pays none, or an unread bag): the place is asked
    again, and chosen again while it still offers it (the game takes one a day at each), 3 asks in
    all with the first. BUILT once it says it was built at today; else the game's other answer, ""
    when it gave none. (A completeness that rose proves nothing: other members build there too.)"""
    for _ask in range(town.SECTION_ASKS - 1):
        since = said_mark(b)
        answer = _ask_place(b, place, since)[1]
        if not answer and _has(b, BUILD):
            b.choose(BUILD)
            confirm(b)
            b.sleep(1.5)
            answer = _build_answer(said_since(b, since))
            if not answer:
                b.close_dialogs()
                continue
        b.close_dialogs()
        return BUILT if answer == MADE_TODAY else answer
    return NOTHING


def _try_places(b: Bot, t: _Builds, places: Iterable[Place], check_only: bool, even_complete: bool = False) -> None:
    for place in places:
        name = place[0]
        if t.finished:
            return
        if name in t.took and not check_only:
            continue
        if name not in t.places:
            t.places.append(name)
        if name in t.took:
            continue                # (check only still lists it among the places it looked at)
        got = _build_at(b, place, check_only, t.trouble, even_complete)
        if got == BUILT and check_only:
            t.can = name
        elif got == BUILT:
            t.built += 1
            t.took.add(name)
        elif got == MADE_TODAY:
            t.used += 1
            t.took.add(name)
            if not check_only:
                note_made(b, "construction", daily.game_day(), name, used=True)
        elif got not in (NOTHING, CLOSED):  # a closed post: the other one may be open
            t.over = got


def highland_entry(number: int) -> str:
    """The Occupied Highlands entry of one of the gang's highlands: "the own Gang's Highland 38"."""
    return r"\bHighland\s+%d(?!\d)" % number


def next_highland(b: Bot, seen: Collection[int], taken: bool = False,
                  whole: set[int] | None = None) -> int | None:
    """From the inner hall into the first of the gang's highlands not seen yet, turning the pages of
    Occupied Highlands. Its number, or None when there is no other. taken: those the gang took from
    other gangs count too, not only its own. whole: filled with every highland listed when the one
    chosen is on the list's last page (every page has then been read), else left empty, so a caller
    that has been to them all needn't come back only to find nothing left."""
    return _into_highland(b, lambda numbers: next((n for n in numbers if n not in seen), None),
                          HELD_HIGHLAND if taken else OWN_HIGHLAND, whole)


def enter_highland(b: Bot, number: int) -> bool:
    """From the inner hall into highland number: one of the gang's own, or one it occupies (a turret's
    keeper can be in either). False when Occupied Highlands doesn't list it."""
    return _into_highland(b, lambda numbers: number if number in numbers else None, HELD_HIGHLAND) is not None


class HighlandShut(Stopped):
    """A highland of the list that didn't let us in; the others can still be visited."""

    def __init__(self, number: int) -> None:
        super().__init__(_("couldn't get into highland {n}", n=number))
        self.number = number


def _left_in_highland(b: Bot) -> None:
    """Stop hands back to the player, who is moved nowhere: said when that is inside a highland."""
    with contextlib.suppress(Exception):
        if b.stop_event.is_set() and b.map_id() == HIGHLAND_MAP:
            b.log(_("still in the highland: its Teleportation circle leads back to the gang's main mansion"),
                  speak=True)


def _into_highland(b: Bot, pick: Callable[[list[int]], int | None], pattern: str = OWN_HIGHLAND,
                   whole: set[int] | None = None) -> int | None:
    """Into the highland pick() takes from a page of the highlands like pattern (the gang's own ones
    by default), turning the pages. whole: as next_highland's."""
    inner_hall(b)
    mid = b.map_id()
    listed: list[int] = []
    if whole is not None:
        whole.clear()
    for _page in _highland_pages(b):
        numbers = [int(n) for t in _texts(b, pattern) for n in re.findall(pattern, t, re.I)]
        listed += numbers
        if pattern == HELD_HIGHLAND:
            held_highlands(b).update(numbers)
        number = pick(numbers)
        if number is not None:
            if whole is not None and not _has(b, NEXT_PAGE):
                whole.update(listed)
            b.choose(highland_entry(number))
            confirm(b)
            try:
                entered = b.wait_map_change(mid, 15)
            except Stopped:
                _left_in_highland(b)
                raise
            if not entered:
                b.close_dialogs()
                raise HighlandShut(number)
            b.log(_("in highland {n}", n=number))
            return number
    b.close_dialogs()
    return None


def _highland_pages(b: Bot) -> Iterator[None]:
    """The pages of Occupied Highlands at the Highland Entrance, one by one, each on screen when
    yielded. A list that doesn't come is asked again from the Highland Entrance (LIST_ASKS asks in
    all), and then it is an error: never taken for a list with no highland left on it. A first page
    that is up with nothing on it is a list: a gang with no highland."""
    for attempt in range(1, LIST_ASKS + 1):
        _talk(b, *HIGHLAND_GATE)
        if b.choose(r"^\s*Occupied Highlands") is None:
            b.close_dialogs()
            raise Stopped(_("the Highland Entrance offers no Occupied Highlands"))
        for page in range(MOST_PAGES):
            if b.wait_dialog(3.0) is None and (page or not b.dialog()["open"]):
                break
            yield
            if not _has(b, NEXT_PAGE):
                return
            b.choose(NEXT_PAGE)
        else:
            return
        b.close_dialogs()
        if attempt < LIST_ASKS:
            b.log(_("the list of highlands didn't come - asking once more"))
            b.sleep(crafting.ENTRANCE_RETRY_GAP)
    raise Stopped(_("the list of highlands didn't come"))


def read_held(b: Bot) -> set[int]:
    """Every highland our gang holds (its own and those it occupies), from all the pages of
    Occupied Highlands at the Highland Entrance, then back out of the menu."""
    inner_hall(b)
    held = held_highlands(b)
    for _page in _highland_pages(b):
        held.update(int(n) for t in _texts(b, HELD_HIGHLAND) for n in re.findall(HELD_HIGHLAND, t, re.I))
        if not _has(b, NEXT_PAGE):
            b.__dict__["held_complete"] = True
    b.close_dialogs()
    return held


def held_complete(b: Bot) -> bool:
    """read_held() went through every page in this run."""
    return bool(b.__dict__.get("held_complete"))


def forget_held(b: Bot) -> None:
    """A new chores run reads which highlands our gang holds again: it may have taken one since."""
    for key in ("held_highlands", "held_complete"):
        b.__dict__.pop(key, None)


def held_highlands(b: Bot) -> set[int]:
    """The highlands our gang holds (its own and those it occupies) that Occupied Highlands listed in
    this run: turret firing never aims at one of them."""
    held: set[int] | None = b.__dict__.get("held_highlands")
    if held is None:
        held = set()
        b.__dict__["held_highlands"] = held
    return held


def leave_highland(b: Bot) -> None:
    """Back to the inner hall by the highland's Teleportation circle ("Return to Main mansion")."""
    mid = b.map_id()
    b.close_dialogs()
    b.walk_to(HIGHLAND_HOME_STAND)
    if b.talk(HIGHLAND_HOME[0], None, HIGHLAND_HOME_STAND) and b.choose(HIGHLAND_HOME[1]) is not None:
        confirm(b)
        b.wait_map_change(mid, 15)
    b.close_dialogs()
    if b.map_id() == mid:
        raise Stopped(_("couldn't get back from the highland"))


@contextlib.contextmanager
def leaving_highland(b: Bot) -> Generator[None]:
    """What is done inside a highland, then back out by leave_highland, however it ended - except
    after a death: we are no longer in there, and Respawned has to reach whoever starts over. After
    Stop nothing is pressed: the character stays, and is told where it is."""
    try:
        try:
            yield
        except Respawned:
            raise
        except BaseException as e:
            if not b.stop_event.is_set():
                _leave_after_trouble(b, e)
            raise
        leave_highland(b)
    finally:
        _left_in_highland(b)


def _leave_after_trouble(b: Bot, why: BaseException) -> None:
    """Out of the highland with a failure or a stop already on its way. Only while we are still in
    there: a "come" or "home" obeyed inside has taken us elsewhere, or beside a player in there, where
    we stay. A way out that fails never takes the place of what is on its way (the run's end, a lost
    game, another character); a death, or the run's end met on the way out, does, unless the run was
    ending already."""
    from . import follow
    final = bool(getattr(why, "final", False))
    try:
        if b.map_id() != HIGHLAND_MAP or follow.next_to(b, getattr(why, "friend", "")):
            return
        leave_highland(b)
    except Respawned:
        if not final:
            raise
    except Stopped as later:
        if later.final and not final:
            raise
    except Exception:           # (the way out failed: what is on its way says more)
        pass


def gang_camps(b: Bot, allowed: Collection[str] = BUILD_PLACES) -> list[str]:
    """The Magic Cannon and Supply Camp under construction, as named in the inner hall, where all
    the hall's NPCs are in view. allowed: which of the two settings (CAMPS) count."""
    entities: list[dict[str, Any]] = b.snap().get("entities", [])
    names = sorted({" ".join(str(e.get("name") or "").split()) for e in entities if e.get("kind") == "npc"})
    return [name for key, rx in CAMPS if key in allowed for name in names if rx.match(name)]


def _build_camps(b: Bot, t: _Builds, cfg: dict[str, Any], check_only: bool) -> None:
    """The Magic Cannon and the Supply Camp the gang is building now, those the player allows."""
    inner_hall(b)
    allowed = [key for key, _rx in CAMPS if cfg.get(key, True)]
    _try_places(b, t, [(name, None, None) for name in gang_camps(b, allowed)], check_only)


def _build_posts(b: Bot, t: _Builds, check_only: bool) -> None:
    inner_hall(b)
    _try_places(b, t, [(name, cell, None) for name, cell in POSTS], check_only)


def _build_highlands(b: Bot, t: _Builds, check_only: bool, even_complete: bool = False,
                     taken: bool = False, fire: Callable[[int], None] | None = None) -> None:
    """The gang's highlands, one after the other, until the day's builds are made. What stands at
    100% is left alone unless even_complete. Each kind of defence takes one repair a day, in
    whichever highland ("You've repaired the crystal turret today"). taken: the highlands the gang
    took from other gangs too. Once every highland on the list has been visited, no last trip to the
    Highland Entrance to find nothing left (only when the whole list was seen: see next_highland).
    fire(number): turret firing's turn in each highland visited, after the repairs."""
    seen = set(t.shut)          # (one that didn't let us in isn't tried again by the 100% pass)
    whole: set[int] = set()
    while not t.finished and any(name not in t.took for name, _stand in HIGHLAND_SITES):
        if whole and whole <= seen:
            return
        try:
            number = next_highland(b, seen, taken, whole)
        except HighlandShut as e:
            seen.add(e.number)
            t.shut.add(e.number)
            _trouble(b, t.trouble, str(e))
            continue
        if number is None:
            return
        seen.add(number)
        with leaving_highland(b):
            _try_places(b, t, [(name, None, stand) for name, stand in HIGHLAND_SITES], check_only, even_complete)
            if fire is not None:
                fire(number)


def _build_steps(b: Bot, t: _Builds, cfg: dict[str, Any], check_only: bool,
                 fire: Callable[[int], None] | None = None) -> list[Callable[[], None]]:
    """In order: highland defences under 100%, what the gang is building, the posts, and last the
    highland defences at 100%, which the game repairs and pays for too. With "build_first" set to
    "posts", what the gang is building and the posts come before the highlands under 100%."""
    highlands = bool(cfg.get("build_highlands", True))
    taken = highlands and bool(cfg.get("build_taken_highlands", False))
    steps: list[Callable[[], None]] = []
    if cfg.get("build_cannon", True) or cfg.get("build_supply", True):
        steps.append(lambda: _build_camps(b, t, cfg, check_only))
    if cfg.get("build_posts", True):
        steps.append(lambda: _build_posts(b, t, check_only))
    if highlands:
        at = len(steps) if cfg.get("build_first") == "posts" else 0
        steps.insert(at, lambda: _build_highlands(b, t, check_only, taken=taken, fire=fire))
        steps.append(lambda: _build_highlands(b, t, check_only, even_complete=True, taken=taken, fire=fire))
    return steps


def _construction_note(t: _Builds, trouble: list[str], check_only: bool) -> tuple[str, bool]:
    places = ", ".join(t.places)
    if check_only:
        if t.can:
            return _("can build at the {post}", post=t.can), False
        return "; ".join(trouble) or _("nowhere to build now (places: {places})", places=places or "-"), False
    if t.over == JOINED:
        return _("you joined the gang today: the game allows no building until tomorrow"), True
    if t.over == TWICE_MADE:
        return _("builds made: {n}; the game's two builds a day are made", n=t.built), True
    if t.built + t.used >= t.want:
        if t.used:
            return _("builds made: {n}; {made} already made today", n=t.built, made=t.used), True
        return _("builds made: {n}", n=t.built), True
    if trouble:
        return problem(_("builds made: {n}; {why}", n=t.built, why="; ".join(trouble))), False
    if not t.places:
        return _("found no place to build"), False
    return _("builds made: {n}; no place took more today (places: {places})", n=t.built, places=places), True


def construction(b: Bot, cfg: dict[str, Any], check_only: bool,
                 fire: Callable[[int], None] | None = None) -> tuple[str, bool]:
    """The day's builds (the game allows two, builds and repairs together) at the places the player
    ticked, in the order of _build_steps. Each pays gang contribution, gang points and arnebia.
    Builds made earlier today (a run cut short, a smaller number then) count.
    fire: turret firing's turn in each highland visited (turretfire.Day.along)."""
    t = _Builds(quota(cfg, "construction"))
    made = made_today(who(b), "construction")
    t.took.update(made.places, made.used)       # (check only names a place Start would still use)
    if not check_only:
        t.built, t.used = made.n, len(made.used)
    for step in _build_steps(b, t, cfg, check_only, fire):
        if t.finished:
            break
        try:
            step()
        except Stopped as e:
            if b.stop_event.is_set() or getattr(e, "final", False):
                raise
            if str(e) not in t.trouble:
                t.trouble.append(str(e))
    return _construction_note(t, t.trouble, check_only)


def feed(b: Bot, cfg: dict[str, Any], check_only: bool) -> tuple[str, bool]:
    """Feed the gang's breed beast at the inner hall's Animal Shed once (it pays: 500 gang
    contribution, 500 gang points, 2000 arnebia)."""
    inner_hall(b)
    t0 = said_mark(b)
    talked = b.talk(*SHED)
    if talked:
        b.wait_dialog(3.0)
    what = next(iter(_texts(b, r"press to feed")), "")
    beast = re.sub(r"(?i);?\s*press to feed\s*$", "", what).strip()
    if not _has(b, FEED):
        b.sleep(ANSWER_WAIT)
        if any(FED_TODAY.search(s) for s in _shown_or_said(b, t0)):
            return _("already fed today"), True
        if not talked:
            raise Stopped(_("couldn't talk to {npc}", npc=SHED[0]))
        return _("the Animal Shed has nothing to feed now"), False
    if check_only:
        return _("would feed: {beast}", beast=beast or "?"), False
    return _feed(b, beast or "?")


def _fed(beast: str, ours: bool) -> tuple[str, bool]:
    """The game says the day's feed is made: ours when we had confirmed one just before."""
    return (_("fed {beast}", beast=beast) if ours else _("already fed today")), True


def _feed(b: Bot, beast: str) -> tuple[str, bool]:
    """Choose "press to feed" and confirm. The feed is known by the arnebia it pays or by "You have
    fed today"; with neither, the Animal Shed is asked again, 3 asks in all, and it stays due."""
    heard: list[str] = []
    confirmed = False               # an earlier ask of ours was confirmed
    for ask in range(town.SECTION_ASKS):
        if ask:
            b.log(_("the feeding isn't confirmed - asking the Animal Shed once more"))
            b.close_dialogs()
            b.sleep(town.SECTION_ASK_GAP)
            since = said_mark(b)
            if not b.talk(*SHED):
                break
            b.wait_dialog(3.0)
            if any(FED_TODAY.search(s) for s in _shown_or_said(b, since)):
                return _fed(beast, confirmed)
            if not _has(b, FEED):
                break
        before, since = _arnebia_in(b), said_mark(b)
        pressed = b.choose(FEED) is not None and confirm(b)
        came = _reward_came(b, before, since)
        heard = said_since(b, since)
        if came:                    # (whatever else was said meanwhile)
            return _("fed {beast}", beast=beast), True
        if any(FED_TODAY.search(s) for s in heard):
            return _fed(beast, confirmed)
        refused = [s for s in heard if REFUSED.search(s)]
        if refused:
            return problem(_("not fed: {why}", why="; ".join(refused))), False
        confirmed = confirmed or pressed
    return problem(_("the feeding of {beast} couldn't be confirmed: {why}", beast=beast,
                     why="; ".join(heard) or _("no answer from the game"))), False


def _chests_held(b: Bot) -> int | None:
    """The Contribution Chests in the bag, read again while the bag can't be read; None when it
    never could be (an unread bag is not an empty one)."""
    for _try in range(3):
        rows = b.bag_rows()
        if not getattr(b, "bag_unread", False):
            return sum(int(r.get("count") or 0) for r in rows
                       if str(r.get("name") or "").strip().lower().startswith(CHEST_ITEM))
        b.sleep(0.25)
    return None


def _chest_refusal(b: Bot, since: int) -> str:
    lines = _shown_or_said(b, since)
    if any(CHESTS_OVER.search(s) for s in lines):
        return "over"
    return "poor" if any(CHEST_POOR.search(s) for s in lines) else ""


def _at_officer(b: Bot) -> bool:
    """The officer's menu open. He patrols, so a talk that misses him is tried again."""
    talked = any(b.talk(CHEST_OFFICER) for _try in range(3))
    if talked:
        b.wait_dialog(3.0)
    return talked


def _exchange_chest(b: Bot, check_only: bool) -> str:
    """One exchange, from the officer on: got, would, over, poor, or what went wrong (silent, no
    offer, no question, no price, no confirm, unseen: confirmed, no chest seen, and the
    contribution may be spent; kept or heavy: confirmed, no chest and nothing spent)."""
    had = None if check_only else _contribution_now(b)     # (before the talk: tells whether it is spent)
    t0 = said_mark(b)
    talked = _at_officer(b)
    if not _has(b, EXCHANGE):
        b.sleep(ANSWER_WAIT)
        return _chest_refusal(b, t0) or ("no offer" if talked else "silent")
    if check_only:
        return "would"
    before = _chests_held(b)
    opened = town.open_section_asked(b, EXCHANGE, lambda: _at_officer(b), CHEST_OFFICER,
                                     final=lambda: bool(_chest_refusal(b, t0)))
    b.sleep(ANSWER_WAIT)
    refusal = _chest_refusal(b, t0)
    if refusal:
        return refusal
    if opened != town.SECTION_OPENED:
        return "no question"
    if not any(CHEST_PRICE.search(s) for s in _shown_or_said(b, t0)):
        return "no price"
    return _confirm_chest(b, t0, before, had)


def _confirm_chest(b: Bot, t0: int, before: int | None, had: int | None) -> str:
    """The question confirmed, then the chest waited for. An exchange the game didn't refuse is
    written down as made when the chest is seen, or when it may have cost the contribution
    (_unseen_chest; had: the contribution before it)."""
    day, since = daily.game_day(), said_mark(b)
    with _counted_if_cut(b, "contribution_chests", day):
        if not confirm(b):
            return "no confirm"
        got = _chest_arrives(b, t0, before)
        if got == "unseen":
            got = _unseen_chest(b, since, had)
    if got in ("got", "unseen"):
        note_made(b, "contribution_chests", day)
    return got


def _unseen_chest(b: Bot, since: int, had: int | None) -> str:
    """Confirmed and no chest seen: the game may refuse in words of its own, so the character sheet
    says whether the contribution was spent. "unseen" (spent, or it can't be told: counted), "kept"
    (nothing spent) or "heavy" (the bag too heavy): those two are not counted, and stay due."""
    heard = said_since(b, since)
    heavy = any(CHEST_HEAVY.search(s) for s in heard)
    b.close_dialogs()
    now = _contribution_now(b)
    spent = None if had is None or now is None else now < had
    if spent or (spent is None and not heavy):
        return "unseen"
    if heard:
        b.log(_("{npc}: {what}", npc=CHEST_OFFICER, what="; ".join(heard)))
    return "heavy" if heavy else "kept"


def _chest_arrives(b: Bot, t0: int, before: int | None) -> str:
    end = b.clock.time() + CHEST_WAIT
    while True:
        now = _chests_held(b)
        if before is not None and now is not None and now > before:
            return "got"
        refusal = _chest_refusal(b, t0)
        if refusal:
            return refusal
        if b.clock.time() >= end:
            return "unseen"
        b.sleep(0.25)


def _contribution(b: Bot) -> int | None:
    """The character sheet's Contribution, which pays for the chests; None when it can't be read."""
    sheet: dict[str, Any] = b.refresh_sheet(force=True) or {}
    have = sheet.get("contribution")
    return have if isinstance(have, int) else None


def _contribution_now(b: Bot) -> int | None:
    """The Contribution of a sheet read just now; None when no fresh one came (an older sheet would
    show nothing spent)."""
    sheet: dict[str, Any] = b.refresh_sheet(force=True) or {}
    have = sheet.get("contribution")
    return have if isinstance(have, int) and sheet.get("age", 0) < CHEST_WAIT else None


def _chest_why(what: str) -> str:
    return {"silent": _("{npc} didn't answer", npc=CHEST_OFFICER),
            "no offer": _("{npc} offers no exchange", npc=CHEST_OFFICER),
            "no question": _("{npc}'s exchange question didn't come", npc=CHEST_OFFICER),
            "no price": _("the game didn't show the 5000 contribution price, so nothing was confirmed"),
            "no confirm": _("the exchange couldn't be confirmed"),
            "poor": _("not enough contribution for another"),
            "over": _("the game allows no more today"),
            "heavy": _("the bag is too heavy for more"),
            "kept": _("no chest came and no contribution was spent, so that exchange isn't counted"),
            "unseen": _("the last exchange was confirmed but no chest was seen in the bag")}[what]


def contribution_chests(b: Bot, cfg: dict[str, Any], check_only: bool) -> tuple[str, bool]:
    """The day's Contribution Chests from Guard Captain Suke, 5000 contribution each, as many as the
    player set, those exchanged earlier today included."""
    want = quota(cfg, "contribution_chests")
    made = 0 if check_only else made_today(who(b), "contribution_chests").n

    def note(n: int, why: str = "") -> str:
        done = _("Contribution Chests exchanged today: {n}", n=n)
        return "; ".join((done, _chest_why(why))) if why else done
    if made >= want:
        return note(made), True
    have = _contribution(b)
    if have is not None and have < CHEST_COST:
        return untried(_("not enough contribution for a Contribution Chest: {have} of {cost}", have=have,
                         cost=CHEST_COST)), False          # (nothing walked to)
    can_pay = want - made if have is None else min(want - made, have // CHEST_COST)
    b.travel(CHEST_MAP, CHEST_SPOT)
    got = made
    for _i in range(can_pay):
        try:
            what = _exchange_chest(b, check_only)
        finally:
            b.close_dialogs()
        if what == "would":
            return _("can exchange contribution for a Contribution Chest"), False
        if what != "got":
            said = note(got + (what == "unseen"), what)
            return (said if what in ("over", "poor") else problem(said)), what == "over"
        got += 1
    if got < want:
        return note(got, "poor"), False
    return note(got), True


# ---------------------------------------------------------------------------------------- the secret room
def char_level(b: Bot) -> int:
    sheet: dict[str, Any] = b.refresh_sheet() or {}
    seen: dict[str, Any] = b.me().get("sheet") or {}
    return int(sheet.get("level") or seen.get("level") or 0)


Room = tuple[int, str, int, int, int, str]       # (level, name, number, people, places, text)


def rooms(texts: Iterable[str]) -> list[Room]:
    """[(level, name, number, people, places, text)] of the room list's entries."""
    out: list[Room] = []
    for t in texts:
        m = ROOM.search(t)
        if m:
            out.append((int(m.group(1)), m.group(2).strip(), int(m.group(3)), int(m.group(4)), int(m.group(5)), t))
    return out


# among rooms of the same level: the emptiest to practise (the best drop), the fullest to share (someone
# to share with), the least crowded that still has someone for both
CROWD: dict[str, Callable[[Room], tuple[int, ...]]] = {
    "empty": lambda r: (r[0], -r[3]),
    "full": lambda r: (r[0], r[3]),
    "company": lambda r: (r[0], r[3] > 0, -r[3]),
}


def pick_room(found: Iterable[Room], level: int, want: str = "", crowd: str = "empty") -> Room | None:
    """The room to enter: one whose name has want in it (the player's choice) or else the highest
    level the character can take, and among those by crowd (CROWD); only rooms with a free place."""
    free = [r for r in found if r[3] < r[4] and (not level or r[0] <= level)]
    named = " ".join(re.sub(r"(?i)\bsecret room\b|\blevel\s+\d+\b", " ", want).split())
    # (a level alone, "Level 60", names no room: none is taken for it rather than the highest)
    want = named or (want.strip() if re.search(r"(?i)\blevel\s+\d", want) else "")
    if want:
        free = [r for r in free if want.lower() in ("%s %s" % (r[1], r[2])).lower()
                or want.lower() in r[1].lower()]
    return max(free, key=CROWD[crowd], default=None)


def _manager(b: Bot) -> None:
    _talk(b, MANAGER, secretroom.MANAGER_AT)


def _summon(b: Bot, cfg: dict[str, Any]):
    """The assistant that practises for us: the player's choice (1-10), once per entry."""
    _manager(b)
    choices = _texts(b, r"^\s*Summoned\b")
    if not choices:
        return _has(b, r"assistant has killed")       # one is out already
    i = min(max(1, int(cfg.get("assistant") or 1)), len(choices)) - 1
    b.choose(r"^\s*%s\s*$" % re.escape(choices[i]))
    confirm(b)
    b.log(_("secret room: {who}", who=choices[i]))
    return True


def _read_manager(b: Bot) -> tuple[str, bool]:
    """(what the Manager's menu says, no assistant out any more), the menu closed again."""
    _manager(b)
    text = town.menu_text(b)
    gone = bool(_texts(b, r"^\s*Summoned\b"))
    b.close_dialogs()
    return text, gone


SHARED, USED, NOT = "shared", "used", "not"    # what became of one share (_share)
RECEIVING = "receiving"      # ... the player chosen has just received one (answered while choosing)
GOT = r"You got \d+ Arnebia for .+ and yourself"
COOLDOWN = r"Action cooldown"
RECEIVING_SAID = r"receiving cooldown"


def _share(b: Bot, cfg: dict[str, Any], visit: secretroom.Visit | None = None) -> tuple[int | None, str]:
    """Share arnebia once, with the first of the player's names in the room (or anyone, if they
    allow it), passing over whoever has just received a share. (the shares made today as the game
    counts them, or None when it didn't say; SHARED, USED when the game says this half hour has had
    its share, or NOT)."""
    passed: list[str] = []
    while True:
        made, got, name = _share_once(b, cfg, visit, passed)
        if got != RECEIVING or len(passed) >= PASS_MOST:
            return made, NOT if got == RECEIVING else got
        b.log(_("secret room: {name} has just received a share - trying someone else", name=name))
        passed.append(name)
        b.close_dialogs()
        b.sleep(REOPEN)


def _share_once(b: Bot, cfg: dict[str, Any], visit: secretroom.Visit | None,
                passed: list[str]) -> tuple[int | None, str, str]:
    """One try of _share: (the game's count, what became of it, the player chosen)."""
    _manager(b)
    if visit is not None:
        visit.note(town.menu_text(b), b.clock.time())
    if b.choose(r"^\s*Share Arnebia") is None:
        return None, NOT, ""
    b.wait_dialog(3.0)
    text = town.menu_text(b)
    m = re.search(r"Choose a player;\s*(\d+)\s*/\s*(\d+)", text)
    made = int(m.group(1)) if m else None
    if m and int(m.group(1)) >= int(m.group(2)):
        return made, NOT, ""
    if re.search(r"CD\s+\d[^|]*remaining", text, re.I):
        b.log(_("secret room: this half hour's share is already made"), speak=True)
        return made, USED, ""
    if b.choose(r"^\s*Choose a player") is None:
        return made, NOT, ""
    b.wait_dialog(3.0)
    players = [(p.group(1), t) for t in _texts(b, PLAYER.pattern) for p in [PLAYER.match(t)] if p]
    names = [w.strip().lower() for w in (cfg.get("share_with") or "").split(",") if w.strip()]
    players = [p for p in players if p[0] not in passed]
    pick = next((p for w in names for p in players if p[0].lower() == w), None)
    if pick is None and cfg.get("share_anyone", True) and players:
        pick = players[0]
    if pick is None:
        b.log(_("secret room: everyone to share with has just received a share") if passed else
              _("secret room: nobody to share arnebia with yet"), speak=not (visit and visit.told_nobody))
        if visit is not None:
            visit.told_nobody = True
        return made, NOT, ""
    mark = said_mark(b)
    b.choose(r"^\s*%s\s*;" % re.escape(pick[0]))
    confirm(b)
    got = _share_answer(b, mark)
    if got == SHARED:
        b.log(_("secret room: shared arnebia with {name}", name=pick[0]), speak=True)
        return (made or 0) + 1, SHARED, pick[0]
    if got != RECEIVING:
        b.log(_("secret room: this half hour's share is already made") if got == USED else
              _("secret room: the game didn't confirm the share with {name}", name=pick[0]), speak=True)
    return made, got, pick[0]


def _share_answer(b: Bot, mark: int) -> str:
    """What the game says to a player chosen for a share, within a few seconds."""
    if not mark:                  # an agent that says nothing: taken as made, as before
        return SHARED
    end = b.clock.time() + SHARE_ANSWER
    while True:
        lines = said_since(b, mark)
        if any(re.search(GOT, line, re.I) for line in lines):
            return SHARED
        if any(re.search(RECEIVING_SAID, line, re.I) for line in lines):
            return RECEIVING
        if any(re.search(COOLDOWN, line, re.I) for line in lines):
            return NOT      # (also said when reopened too fast: the menu tells a half hour's share made)
        if b.clock.time() >= end:
            return NOT
        b.sleep(0.3)


def _enter_room(b: Bot, cfg: dict[str, Any], check_only: bool, back_to: town.Place | None = None,
                need_time: bool = False, crowd: str = "empty"):
    """From an instructor into the chosen secret room. (entered, what to say). back_to: where the
    trip goes afterwards (a farming run's farm): the instructor cheapest there and back is chosen.
    need_time: we go in to practise only, so not when today's practice time is used up. crowd: which
    of the rooms (pick_room)."""
    town.visit(b, "instructor", back_to=back_to)
    if b.choose(r"^\s*Secret room training") is None:
        return False, _("the instructor offers no secret room training")
    b.wait_dialog(3.0)
    if b.choose(r"^\s*Enter the secret room to practice") is None:
        return False, _("the instructor offers no secret room now")
    b.wait_dialog(3.0)
    text = town.menu_text(b)
    today = re.search(r"training time is ([^,|]+), and you can enter (\d+) more times", text, re.I)
    found = rooms(_texts(b, r"secret room"))
    room = pick_room(found, char_level(b), (cfg.get("room") or "").strip(), crowd)
    say = today.group(0) if today else ""
    out_of_entries = bool(today) and int(today.group(2)) <= 0
    wanted_room = (cfg.get("room") or "").strip()
    none_free = (_("no free secret room called {name} for this level", name=wanted_room) if wanted_room
                 else _("no secret room for this level has a free place"))
    if check_only:
        if out_of_entries:
            return False, say
        return False, "; ".join(x for x in (say, _("would enter {room}", room="%s %d" % (room[1], room[2]))
                                            if room else none_free) if x)
    if out_of_entries:
        save_day(b, lambda: put(who(b), NO_ENTRY_LEFT, True))        # no more trips today
        return False, say
    if today and _no_time(today.group(1)):
        save_day(b, lambda: put(who(b), NO_TIME_LEFT, True))         # nothing more to practise today
        if need_time:
            return False, say
    if room is None:
        return False, none_free
    mid = b.map_id()
    # the number runs straight into stray characters ("room 2ï¿½ï¿½ Number of people"): no \b
    b.choose(r"Level\s+%d\s+%s\s+secret room\s+%d(?!\d)" % (room[0], re.escape(room[1]), room[2]))
    confirm(b)
    if not b.wait_map_change(mid, 15):
        b.close_dialogs()
        return False, _("couldn't get into the secret room")
    return True, "%s %d" % (room[1], room[2])


def _no_time(said: str) -> bool:
    """"training time is 0 seconds": none left. A wording with no number in it isn't taken for none."""
    numbers = [int(n) for n in re.findall(r"\d+", said)]
    return bool(numbers) and not any(numbers)


def slot(t: float) -> int:
    """Which half hour of the clock t is in: each takes one share."""
    return int(t // SLOT)


def to_next_slot(t: float) -> float:
    return SLOT - t % SLOT


def shares(name: str | None) -> tuple[int, set[int]]:
    """(shares made today, the half hours they were made in)."""
    s: dict[str, Any] = done_today(name).get("_shares") or {}
    slots: list[int] = s.get("slots", [])
    return int(s.get("count", 0)), set(slots)


def _note_share(name: str | None, count: int, t: float) -> None:
    made, used = shares(name)
    used.add(slot(t))
    put(name, "_shares", {"count": max(made, count), "slots": sorted(used)})


def _share_here(b: Bot, cfg: dict[str, Any], visit: secretroom.Visit | None = None) -> int:
    """One share in this half hour, unless today's are made or this half hour's is. The day's count."""
    name = who(b)
    made, used = shares(name)
    now = b.clock.time()
    if made >= SHARES_A_DAY or slot(now) in used:
        return made
    count, got = _share(b, cfg, visit)
    b.close_dialogs()
    if got != NOT:
        save_day(b, lambda: _note_share(name, count or made + (got == SHARED), now))
    elif count is not None and count > made:     # the game's own count
        save_day(b, lambda: put(name, "_shares", {"count": count, "slots": sorted(used)}))
    return shares(name)[0]


def _pause(b: Bot, most: float) -> None:
    """Wait before the next look in the room, most seconds at the most."""
    if b.clock.wait(b.stop_event, min(secretroom.every(b), max(1.0, most))):
        raise Stopped(_("stopped by you"), final=True)


def _wait_slot(b: Bot, cfg: dict[str, Any], visit: secretroom.Visit) -> str:
    """Wait in the room for the next half hour to start (and a few seconds more), watching over
    the room meanwhile, and looking every RECHECK seconds for someone to share with while this half
    hour's share isn't made. "" once it has, else why the stay is over (secretroom.tick)."""
    end = b.clock.time() + to_next_slot(b.clock.time()) + 5
    b.log(_("secret room: waiting for the next half hour ({n} min)",
            n=max(1, round((end - b.clock.time()) / 60))), speak=True)
    look = b.clock.time() + RECHECK
    while b.clock.time() < end:
        why = secretroom.tick(b, visit)
        if why:
            return why
        if b.clock.time() >= look:
            if _share_while(b, cfg, visit, later=True) >= SHARES_A_DAY:     # (nothing asked once this one is made)
                return ""                                                   # (the day's last: nothing to wait for)
            look = b.clock.time() + RECHECK
        _pause(b, min(end, look) - b.clock.time())
    return ""


def _share_while(b: Bot, cfg: dict[str, Any], visit: secretroom.Visit, later: bool = False) -> int:
    """A share of this half hour. A Manager who doesn't answer costs that share only, not the
    practice, nor (later) what the visit has shared already."""
    try:
        return _share_here(b, cfg, visit)
    except Stopped as e:
        if secretroom.ends_the_run(b, e) or (not later and visit.remaining(b.clock.time()) <= 0):
            raise
        b.log(_("couldn't share in this half hour: {why}", why=e) if later else
              _("no arnebia shared this time: {why}", why=e))
        b.close_dialogs()
        return shares(who(b))[0]


def _practise(b: Bot, cfg: dict[str, Any], visit: secretroom.Visit, share: bool) -> str:
    """The shares (waiting for each half hour), then the rest of the practice asked for. "" when
    it is all done, else why the stay is over (secretroom.tick)."""
    made = _share_while(b, cfg, visit) if share else shares(who(b))[0]
    waited = False
    while share and made < SHARES_A_DAY:
        now = b.clock.time()
        # The next half hour too far to wait for: still stayed for while nothing was shared in this one
        # (somebody may come; one last try as the next starts), since the entry is spent already.
        if to_next_slot(now) > max(WAIT_MAX, visit.wait, visit.remaining(now)) \
                and (waited or slot(now) in shares(who(b))[1]):
            break
        waited = True
        why = _wait_slot(b, cfg, visit)
        if why:
            return why                  # (practice time ran out: the game sent us out...)
        made = _share_while(b, cfg, visit, later=True)
    if visit.remaining(b.clock.time()) > 0:
        b.log(_("secret room: practising ({n} min)", n=max(1, round(visit.remaining(b.clock.time()) / 60))),
              speak=True)
    while visit.remaining(b.clock.time()) > 0:
        why = secretroom.tick(b, visit)
        if why:
            return why
        _pause(b, visit.remaining(b.clock.time()))
    return ""


def _in_room(b: Bot, cfg: dict[str, Any], visit: secretroom.Visit, share: bool) -> str:
    """One stay in the room we stand in: an assistant out, the shares, the practice, then out again
    (not when the game is gone or another character's: nothing is pressed there; nor beside a
    player who called us into it). "" when what was asked is done, else why it ended early."""
    noted = getattr(b, "gear_start", None) is None
    if noted:
        gearthrow.note_start(b)     # what is in the bag now is never thrown away as loot of the room
    visit.begin(b.clock.time())
    press = True
    try:
        beasts.take_off(b)        # no beast is needed in there, and it would spend its fusion
        for _asked in range(ASKS):
            if not _summon(b, cfg):
                raise Stopped(_("the Secret room Manager summoned no assistant"))
            b.close_dialogs()
            secretroom.read(b, visit)
            if not visit.gone:            # (still offering the assistants: none came)
                break
        else:
            raise Stopped(_("the Secret room Manager summoned no assistant"))
        why = _practise(b, cfg, visit, share)
        if atlas.kind(b.map_id()) == "secret_room":
            secretroom.read(b, visit)         # the last count, before going out
        return why
    except (GameLost, WrongCharacter, GameBroken):
        press = False
        raise
    except Stopped as e:
        from . import follow        # (a `come` that brought us beside a player in here: we stay)
        press = not follow.next_to(b, getattr(e, "friend", ""))
        raise
    finally:
        visit.leave(b.clock.time())
        if noted:
            b.__dict__["gear_start"] = None    # (a farm that follows notes its own start)
        if press and atlas.kind(b.map_id()) == "secret_room":
            if b.stop_event.is_set():       # Stop hands back to the player, who is moved nowhere
                b.log(_("still in the secret room: the assistant keeps going and the drop time runs"), speak=True)
            else:
                b.close_dialogs()
                _leave_room(b)


def _leave_room(b: Bot) -> None:
    """Out by the Action menu, asked for again when it doesn't come."""
    for _asked in range(ASKS):
        if b.leave_instance() or atlas.kind(b.map_id()) != "secret_room":
            return
    b.log(_("couldn't leave the secret room - the character is still inside"), speak=True)


def out_if_inside(b: Bot) -> None:
    """Nothing to do in the room we stand in: out of it, as a visit ends, or the drop time would run on."""
    if atlas.kind(b.map_id()) == "secret_room":
        b.log(_("secret room: nothing to do in there - going out"), speak=True)
        b.close_dialogs()
        _leave_room(b)


def _unload_trip(b: Bot, visit: secretroom.Visit) -> bool:
    """The bag stayed full and the player wants a town trip: sell and store by the bag manager's
    rules. True to go back into a room and practise on."""
    b.log(_("the bag is full - going to sell and store by the bag manager's rules, then back to the secret room"),
          speak=True)
    try:
        moved = town.unload(b)
    except Stopped as e:
        if secretroom.ends_the_run(b, e):
            raise
        b.log(_("couldn't sell and store: {why} - no more practice in the secret room", why=e), speak=True)
        return False
    sheet: dict[str, Any] = b.refresh_sheet(force=True) or {}
    most = sheet.get("maxload") or 0
    if most > 0 and 100.0 * sheet.get("load", 0) / most >= b.p.get("bag_full_at", 100):
        b.log(_("the bag is still full after the town trip - no more practice in the secret room"), speak=True)
        return False
    if moved == 0:                  # (a bag held just under full: the same walk would follow at once)
        b.log(_("nothing left the bag on the town trip - no more practice in the secret room"), speak=True)
        return False
    if visit.left <= 0:
        return False
    if secretroom.drop_reached(b, force=True):
        b.log(_("the drop time is down to what you keep - no more practice in the secret room"), speak=True)
        return False
    if (need := secretroom.level_near(b, force=True)) is not None:
        b.log(_("the next level needs only {n} experience - no practice in the secret room", n=need), speak=True)
        return False
    return True


def _note_practised(name: str | None, seconds: float) -> None:
    if seconds >= 1:
        with contextlib.suppress(OSError):
            put(name, PRACTISED, int(done_today(name).get(PRACTISED) or 0) + int(seconds))


def trip_over(b: Bot, used_before: set[int]) -> None:
    """A farm's trip is over (used_before: the half hours shared in as it left). After PAUSE_AFTER in
    a row that shared nothing, no trip for PAUSE: each one costs one of the day's entries."""
    name = who(b)
    _made, used = shares(name)
    with contextlib.suppress(OSError):
        if used != used_before:
            put(name, TRIP_MISSES, 0)
            return
        misses = int(done_today(name).get(TRIP_MISSES) or 0) + 1
        if misses >= PAUSE_AFTER:
            put(name, TRIP_PAUSE, clock_for(b).time() + PAUSE)
            b.log(_("secret room: two trips in a row shared nothing - no more trips for two hours"), speak=True)
            misses = 0
        put(name, TRIP_MISSES, misses)


def share_visit(b: Bot, cfg: dict[str, Any], practise: int = 0,
                back_to: town.Place | None = None, share: bool = True) -> tuple[int, str]:
    """One visit: into a room, an assistant out (the game lets us share only then), a share in this
    half hour, another as the next one starts when that is near (or every half hour while
    practising for `practise` minutes), then out. (shares made today, where). back_to: where the
    trip goes afterwards (a farming run's farm), so the instructor is chosen for there and back.
    A farm's trip waits for the next half hour as long as it leaves before one (trip_lead): a short
    way there would otherwise share once and mean a second trip."""
    wait = WAIT_MAX if back_to is None else trip_lead(cfg)
    return _visit(b, cfg, 60.0 * practise, back_to, share=share, wait=wait)


def trip_lead(cfg: dict[str, Any]) -> float:
    """How long before a half hour a farming run leaves for the secret room, in seconds."""
    return 60.0 * max(1, int(cfg.get("trip_lead") or 10))


def _visit(b: Bot, cfg: dict[str, Any], seconds: float, back_to: town.Place | None = None,
           until_done: bool = False, share: bool = True, wait: float = WAIT_MAX) -> tuple[int, str]:
    """share_visit, practising for seconds in the room. until_done: until today's practice time or
    the drop time kept is used. share: False to practise only. wait: how far off the next half hour
    may be for its share to be waited for."""
    name = who(b)                  # the key _share_here writes the shares under
    day = daily.game_day()
    b.share_tried = slot(b.clock.time())
    b.room_ended = ""              # why the last stay ended early (secretroom.tick), if it did
    where = atlas.label(b.map_id())
    if seconds and secretroom.drop_reached(b, force=True):
        if until_done:
            raise Stopped(_("the drop time is down to what you keep"))
        b.log(_("the drop time is down to what you keep - no practice in the secret room"), speak=True)
        seconds = 0.0
    if seconds and (need := secretroom.level_near(b, force=True)) is not None:
        if until_done:
            raise Stopped(_("the next level needs only {n} experience", n=need))
        b.log(_("the next level needs only {n} experience - no practice in the secret room", n=need), speak=True)
        seconds = 0.0
    left = share and shares(name)[0] < SHARES_A_DAY         # a share still to make today
    if not seconds and not (left and _share_due(name, b.clock.time(), wait)):
        out_if_inside(b)
        return shares(name)[0], ""                  # nothing to practise or share: no entry spent
    crowd = ("company" if left else "empty") if seconds else "full"
    visit = secretroom.Visit(left=seconds, read=_read_manager, wait=wait)
    back = False
    why = ""
    try:
        while True:
            if atlas.kind(b.map_id()) != "secret_room":
                try:
                    entered, said = _enter_room(b, cfg, False, back_to, need_time=until_done or back or not share,
                                                crowd=crowd)
                    if not entered:
                        raise Stopped(said)
                except Stopped as e:
                    if not back or secretroom.ends_the_run(b, e):
                        raise
                    b.log(_("couldn't go back to the secret room: {why}", why=e), speak=True)
                    break
                where = said
                if done_today(name).get(NO_TIME_LEFT):
                    visit.left = 0.0        # the instructor says none is left: the shares only
            why = _in_room(b, cfg, visit, share)
            if why != "unload" or not _unload_trip(b, visit):
                break
            back = True
    finally:
        secretroom.report(b, visit)
        b.room_ended = why
        # the daily chore's practice; "time": the game has no more today. (A visit past the game's
        # midnight is left out: it would count against the new day's.)
        if not until_done and daily.game_day() == day:
            _note_practised(name, seconds - (0.0 if why == "time" else visit.left))
    return shares(name)[0], where


def practise_for_potions(b: Bot) -> None:
    """Out of potions while farming: practise in the secret room (no potions are needed there) until
    today's practice time or the drop time kept is used. The room and the assistant are the daily
    chores'; arnebia is shared only when that chore is on."""
    from . import restarts
    if restarts.holding(b) is not None:     # (not put_off: its line is about trips to town)
        raise Stopped(_("the server restarts within minutes"))
    cfg = config(b.p)
    _visit(b, cfg, secretroom.PRACTICE_MOST, until_done=True, share=room_use(cfg) in SHARING)


def trip_due(b: Bot) -> bool:
    """A farming run should leave for the secret room now: sharing is on, today's shares aren't all
    made, this half hour's isn't, and the next half hour starts within trip_lead minutes - so one
    short visit shares in both. Looked at every TRIP_CHECK seconds, once per half hour."""
    now = b.clock.time()
    if now - getattr(b, "trip_checked", 0.0) < TRIP_CHECK:
        return False
    b.trip_checked = now
    cfg = config(b.p)
    if not (room_use(cfg) in SHARING and cfg.get("share_trips")):
        return False
    if getattr(b, "share_tried", None) == slot(now):
        return False
    today = done_today(who(b))
    if today.get(NO_ENTRY_LEFT) or now < float(today.get(TRIP_PAUSE) or 0):
        return False
    made, used = shares(who(b))
    return (made < SHARES_A_DAY and slot(now) not in used
            and to_next_slot(now) <= trip_lead(cfg))


def _share_due(name: str | None, now: float, wait: float) -> bool:
    """This half hour's share is still to make, or the next half hour is near enough to wait for."""
    return slot(now) not in shares(name)[1] or to_next_slot(now) <= wait


def _nothing_to_share(name: str | None, now: float) -> tuple[str, bool] | None:
    """(what to say, done for the day) when a chore has no share to make now."""
    made = shares(name)[0]
    if made >= SHARES_A_DAY:
        return _("shared arnebia {n} of {all} times today", n=made, all=SHARES_A_DAY), True
    if not _share_due(name, now, WAIT_MAX):
        return untried(_("this half hour's share is already made - the next one in {n} min",
                         n=max(1, round(to_next_slot(now) / 60)))), False
    return None


def _nothing_in_the_room(b: Bot, use: str, minutes: int, practise: int) -> tuple[str, bool] | None:
    """(what to say, done for the day) when the chore has nothing to do in a room now."""
    if done_today(who(b)).get(NO_ENTRY_LEFT) and atlas.kind(b.map_id()) != "secret_room":   # (inside: it goes on)
        return _("no secret room entry left today"), True
    if use in PRACTISING and not minutes:
        return untried(_("no practice minutes set")), False
    if use == "train" and not practise:
        return _("today's practice in the secret room is done"), True
    return None if practise else _nothing_to_share(who(b), b.clock.time())


def secret_room(b: Bot, cfg: dict[str, Any], check_only: bool):
    """A visit to share arnebia, to practise, or both (room_use). Done for the day once the day's
    five shares are made; a practice without sharing once it is done."""
    use = room_use(cfg)
    share = use in SHARING
    minutes = max(0, int(cfg.get("practice_minutes") or 0)) if use in PRACTISING else 0
    # (what was practised earlier today isn't done again, and nothing once the game has no more time)
    practise = max(0, minutes * 60 - int(done_today(who(b)).get(PRACTISED) or 0)) // 60
    if done_today(who(b)).get(NO_TIME_LEFT):
        practise = 0
    if check_only:
        if atlas.kind(b.map_id()) == "secret_room":
            _manager(b)
            left = practice_left(town.menu_text(b))
            return _("in {room}; practice time left: {m} minutes", room=atlas.label(b.map_id()),
                     m="?" if left is None else left // 60), False
        return _enter_room(b, cfg, True, crowd=("company" if share else "empty") if practise else "full")[1], False
    if nothing := _nothing_in_the_room(b, use, minutes, practise):
        out_if_inside(b)            # (left in there by a Stop: the drop time would run on)
        return nothing
    day, was = daily.game_day(), _room_got(who(b))
    try:
        # (practising spends the drop time and gives experience: no time past the day's stop for it)
        with at_the_stop(b) if practise else contextlib.nullcontext():
            made, where = share_visit(b, cfg, practise, share=share)
    except Respawned:           # (on the way or in the room: the chore is told, the others go on)
        raise Stopped(_("died on the secret room visit")) from None
    except Stopped as e:
        if secretroom.ends_the_run(b, e):
            raise
        if use == "train" and done_today(who(b)).get(NO_TIME_LEFT):
            return _("today's practice in the secret room is done"), True
        if done_today(who(b)).get(NO_ENTRY_LEFT):    # (none left today: nothing went wrong)
            return str(e), False
        raise
    same_day = daily.game_day() == day            # (past the game's midnight, the new day's is still due)
    if not share:
        if not where:
            return untried(_("no practice in the secret room this time")), False
        # (an assistant gone before its time: the rest is still to practise)
        note = _("{room}: practised in the secret room", room=where)
        done = same_day and b.room_ended != "gone"
    elif not where:             # (the practice was refused, with no share to make: nowhere was gone)
        return _nothing_to_share(who(b), b.clock.time()) or (
            untried(_("no practice in the secret room this time")), False)
    else:
        note = _("{room}: shared arnebia {n} of {all} times today", room=where, n=made, all=SHARES_A_DAY)
        done = same_day and made >= SHARES_A_DAY
    # a visit that shared or practised isn't done for the day, but it is no failed try either
    return (untried(note) if _room_got(who(b)) != was else note), done


def _room_got(name: str | None) -> tuple[int, int]:
    """(shares made, seconds practised by the chore) today."""
    return shares(name)[0], int(done_today(name).get(PRACTISED) or 0)


def firing(b: Bot, cfg: dict[str, Any], check_only: bool) -> tuple[str, bool]:
    """Each listed turret fires once a day (turretfire.py)."""
    return turretfire.firing(b, cfg, check_only)


DO = {"bank": bank, "pet_rebirth": pet_rebirth, "donation": donation, "construction": construction,
      "firing": firing, "feed": feed, "contribution_chests": contribution_chests, "secret_room": secret_room}
