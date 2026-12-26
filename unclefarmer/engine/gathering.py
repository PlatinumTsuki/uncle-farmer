"""Gathering: fishing, mining and collecting herbs, then selling what they bring in.

What the game says about it (its help pages and texts, and sessions logged in the game):
  - A character learns one production skill (Mining, Collect Herbs or Fishing, at the gang's Guru
    Elder or Master Pepper) and it ranks up: Newbie, Oldhand, Elite, Expert, Master, Grand Master.
    The server's login list carries the rank ("13,5,Fishing"); agent 49 keeps it for us
    (`mem skills` profession_ranks), the client itself drops it.
  - The skill works only in its own areas: waters, mining areas, herbal gardens, and the gang's
    production area. It is started from the bag's Profession skills panel (the skill, the use key,
    "Confirm"); from then on the game casts it by itself, about every two seconds (IN op=41 "<our
    id>,<n>,Fishing"), and each cast puts its catch into the bag ("4 Ice Crab"). It stops when we
    move or fight, when the bag is too heavy ("overweight"), or when Vitality runs out ("lack of
    vitality"); more Vitality costs diamonds, which the bot never spends.
  - The gang's production area (Lake, Mining Area, Herbal Garden): its entrance stands in the
    inner hall ("lake of the gang; level 3; saturation 99.9%", "Entry costs 0 arnebia", "Enter"),
    one entry a day for a fee the gang sets (members enter free, from either hall); after 30 minutes
    the game puts the player back in the city beside the Gang Entrance, and its Teleportation circle
    takes them out sooner, into the base's outer hall. Its level (1 to 5) and its saturation (100%
    the most) make what it gives; its half hour takes about half the day's Vitality (53 of 100).
  - Buyers: the Aquaculture, Ore and Herb Buyers in the capitals (town.sell_collection).

Places: gangs' areas first, each once a game day, in the player's order - our own gang's and other
gangs' by name (players gather in friends' and allied gangs too, which find them through the Gang
Entrance's "all gangs" list); then outside, at one of the player's own places (Tools, Gathering:
"Add where I stand") or one where the game has been seen to let players gather
(data/gathering.json). The best is the highest-level area whose monsters the character can take;
a place where gathering never starts is remembered for the skill's rank and passed over until the
rank rises.
"""

from __future__ import annotations

import copy
import datetime as dt
import math
import re
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from .. import atlas, daily, datafile, jsonio as json, travel
from ..i18n import N_, _
from . import beasts, chores, crafting, pets, smith, town
from .bot import Bot, CONFIRM, Respawned, Stopped
from .botparts.health import SHEET_WAIT

SKILLS: dict[str, dict[str, str]] = {
    "Fishing": {"kind": "fish", "entrance": "Lake Entrance"},
    "Mining": {"kind": "ore", "entrance": "Mining Area Entrance"},
    "Collect Herbs": {"kind": "herb", "entrance": "Herbal Garden Entrance"},
}
SKILL_NAMES = (N_("Fishing"), N_("Mining"), N_("Collect Herbs"))     # SKILLS' names, for translators
RANKS = (N_("Newbie"), N_("Oldhand"), N_("Elite"), N_("Expert"), N_("Master"), N_("Grand Master"))
# A gang base has two production areas. Their entrances stand at the inner hall's west and east
# ends (2,40 and 79,40), and again in the outer hall (2,80 and 79,80): seen in a base 2026-11-07,
# the Lake Entrance west, the Herbal Garden Entrance east. Which two areas a gang has differs from
# gang to gang; where their entrances stand doesn't (every base has the same layout).
AREA_SPOTS = ((2, 40), (79, 40), (2, 80), (79, 80))
HALLS_MEET = 60                               # the inner hall is y < 60, the outer y > 60
GANG_AREAS = travel.GANG_AREAS                # the production areas' maps: mine valleys, gardens, lakes
PANEL = 6                 # the bag's Profession skills panel
START_WAIT = 6.0          # seconds a start has to bring its first cast
QUIET = 9.0               # no cast of ours for this long (the game casts every ~2 s): it stopped
LOOK = 1.0                # seconds between looks while gathering
STARTS = 3                # starts in a row that bring no cast: the place doesn't take us
LEFT_MOST = 5             # times the character may be moved off the place (deaths...) in one run
WAY_TRIES = 2             # failed ways to the place the player named before no other place is used
STILL_GOING = 4000        # ms: a cast of ours this recent means the skill is still going (don't touch it)
RETRY_INSIDE = 30.0       # a gang's area: seconds between starts once STARTS of them brought nothing
AREA_MOST = 45 * 60.0     # seconds in a gang's area at most: its half hour ends well before
HALF_HOUR_VITALITY = 53   # Vitality a gang area's half hour takes, about (said by a player, 2026-12-11)
FEE_VITALITY_LEAST = 10  # Vitality under which no entry fee is spent (about 6 minutes' gathering)
RECHECK_DAYS = 7          # a gang found without an area: looked at again after this many days
GANG_DONE = "_gang_area"  # today's gang area visit in the chores' done list
VITALITY = re.compile(r"lack of vitality", re.I)
OVERWEIGHT = re.compile(r"overweight", re.I)
AREA_LINE = re.compile(r"level\s+(\d+)\s*;\s*saturation\s+([\d.]+)\s*%", re.I)
FEE = re.compile(r"Entry costs\s+(\d+)\s+arnebia", re.I)
DEFAULTS: dict[str, Any] = {
    "gang": True,             # gangs' production areas first, each once a game day
    "gangs": [""],            # ... these, in order: "" our own gang, else a gang's name
    "gang_fee_max": 20000,    # ... for an entry fee of at most this
    "gang_min_saturation": 80,  # ... and a saturation of at least this percent (100: the most it gives)
    "gang_prefer_level": False,  # ... the highest-level area first (the list's order otherwise, and on a tie)
    "outside": True,          # outside places (after the gang's area, or without one)
    "place": "",              # "": the best for the character; else a place's name
    "places": [],             # the player's own: {"name", "skill", "map", "x", "y"}
    "known_places": True,     # the places the bot knows from the game
    "above": 5,               # an area's monsters at most this many levels above the character
    "minutes": 0,             # 0: until Vitality runs out
    "stop_vitality": 0,       # outside: stop once the sheet's Vitality is down to this (0: until it runs out)
    "sell": True,             # sell the collection at the buyer
    "store": False,           # ... or put it in the storehouse instead (to sell at the market later)
    "sell_before_outside": False,  # require a verified sale before leaving to gather outside
    "when_full": "sell",      # the bag full outside: "sell" and come back, or "stop"
    "free_load": 1000,        # before setting out: less room left than this (load) is a full bag
    "refused": {},            # place key -> the rank the game didn't let us gather there at
}
# What runs learn is kept under the profile's own keys, not in "gathering": a profile is saved key by key, and the
# settings a run started with, written back with it, undid what the player changed in Tools, Gathering meanwhile
# (and the window, saving its settings, undid what the run had learnt).
AREAS_KEY = "gathering_areas"      # "<gang>|<skill>" -> {"level", "seen"} or {"none": days seen, "seen"}
REFUSED_KEY = "gathering_refused"  # place key -> the rank the game didn't let us gather there at
LEARNT = ("areas", "refused")      # config() keys read from AREAS_KEY / REFUSED_KEY, never saved in "gathering"
OLD_SATURATION = 0                 # gang_min_saturation of settings saved before it existed (2026-11-18)


def config(p: dict[str, Any]) -> dict[str, Any]:
    """The profile's gathering settings, with every setting filled in, and what runs learnt (the
    gangs' areas, the places that refused us). Settings saved before a setting existed keep its old
    value where its default changed since: gang_min_saturation (80 for settings never saved)."""
    saved: object = p.get("gathering")
    mine: dict[str, Any] = dict(saved) if json.is_object(saved) else {}
    cfg = {**copy.deepcopy(DEFAULTS), **{k: v for k, v in mine.items() if k not in LEARNT}}
    if mine and "gang_min_saturation" not in mine:
        cfg["gang_min_saturation"] = OLD_SATURATION
    for key, default in DEFAULTS.items():
        if isinstance(default, (int, float)) and not isinstance(default, bool):
            cfg[key] = _number(cfg.get(key), default)     # (a hand-edited or broken file: never a crash)
    cfg["refused"] = refusals(p)
    areas: object = p.get(AREAS_KEY)
    cfg["areas"] = copy.deepcopy(dict(areas)) if json.is_object(areas) else {}
    return cfg


def _number(value: object, default: float) -> Any:
    """value as a number of the default's kind; the default when it isn't one."""
    try:
        n = float(value)                  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    if math.isnan(n) or math.isinf(n):
        return default
    return int(n) if isinstance(default, int) else n


def refusals(p: dict[str, Any]) -> dict[str, int]:
    """The places that refused us (place key -> rank): the old "gathering" ones, then REFUSED_KEY's."""
    saved: object = p.get("gathering")
    out: dict[str, int] = {}
    for rows in ((saved or {}).get("refused") if json.is_object(saved) else None, p.get(REFUSED_KEY)):
        if json.is_object(rows):
            out.update({str(k): _number(v, -1) for k, v in rows.items()})
    return out


def saved_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """What the window saves in the profile's "gathering": the settings, not what runs learnt."""
    return {k: v for k, v in cfg.items() if k not in LEARNT}


def rank_name(rank: int | None) -> str:
    if rank is None or not 0 <= rank < len(RANKS):
        return _("rank unknown")
    return _(RANKS[rank])


def kind_of(skill: str) -> str:
    return SKILLS[skill]["kind"]


# ---------------------------------------------------------------------------------------- the skill
def skill_of(skills: dict[str, Any]) -> tuple[str | None, int | None]:
    """(the character's gathering skill, its rank or None) from a `mem skills` answer."""
    ranks: dict[str, Any] = skills.get("profession_ranks") or {}
    rows: list[dict[str, Any]] = skills.get("profession") or []
    for r in rows:
        if r.get("name") in SKILLS:
            rank = ranks.get(str(r.get("id")))
            return r["name"], (int(rank) if rank is not None else None)
    return None, None


def read_skill(b: Bot) -> tuple[str | None, int | None]:
    sk = b.a.json("mem skills")
    return skill_of(sk if json.is_object(sk) and "error" not in sk else {})


def read_level(b: Bot) -> int | None:
    """Get a current sheet before ranking places, including a request already in flight."""
    sheet = b.refresh_sheet(force=True)
    end = b.clock.time() + SHEET_WAIT
    while True:
        if sheet:
            level = sheet.get("level")
            if isinstance(level, (int, float)) and level > 0 and sheet.get("age", 0) <= 3:
                return int(level)
        if b.clock.time() >= end:
            b.log(_("couldn't read the character level for Gathering"), speak=True)
            return None
        b.sleep(0.1)
        sheet = b.me().get("sheet")


# ---------------------------------------------------------------------------------------- places
def place_key(p: dict[str, Any]) -> str:
    return "%s:%d:%d,%d" % (p["skill"], int(p["map"]), int(p["x"]), int(p["y"]))


def area_level(mid: int, x: float, y: float) -> int | None:
    """The level of the area a cell is in: its monster zone's, or the nearest zone's on that map."""
    best = None
    for z in atlas.zones(mid):
        lv = z.get("level")
        if lv is None:
            continue
        x0, y0, x1, y1 = z["rect"]
        dx = max(x0 - x, 0, x - x1)
        dy = max(y0 - y, 0, y - y1)
        d = math.hypot(dx, dy)
        if best is None or d < best[0] or (d == best[0] and lv > best[1]):
            best = (d, lv)
    return best[1] if best else None


def known_places(skill: str) -> list[dict[str, Any]]:
    """The places where the game has been seen letting players gather with this skill."""
    got: dict[str, Any] = datafile.read_or("gathering.json", dict, {})
    rows: object = got.get("places")
    return [dict(r, source="known") for r in (rows if json.is_array(rows) else [])
            if json.is_object(r) and r.get("skill") == skill]


def label(p: dict[str, Any]) -> str:
    """How a place is named to the player."""
    if p.get("name"):
        return p["name"]
    return _("{map} at {x},{y}", map=atlas.label(int(p["map"])), x=int(p["x"]), y=int(p["y"]))


def places(cfg: dict[str, Any], skill: str) -> list[dict[str, Any]]:
    """Every outside place for the skill, the player's own first, each with its area's level."""
    mine: list[dict[str, Any]] = cfg.get("places") or []
    own: list[dict[str, Any]] = [dict(p, source="mine") for p in mine if p.get("skill") == skill]
    known = known_places(skill) if cfg.get("known_places", True) else []
    seen = {place_key(p) for p in own}
    out: list[dict[str, Any]] = []
    for row in own + [k for k in known if place_key(k) not in seen]:
        if int(row["map"]) in GANG_AREAS:
            continue              # a gang's area is entered by its entrance, never walked to
        p: dict[str, Any] = dict(row)
        p.setdefault("level", area_level(int(p["map"]), float(p["x"]), float(p["y"])))
        p["label"] = label(p)
        out.append(p)
    return out


def usable(p: dict[str, Any], level: int | None, rank: int | None, cfg: dict[str, Any]) -> bool:
    """Not refused at this rank (a better rank tries again), its monsters within reach."""
    refusals: dict[str, int] = cfg.get("refused") or {}
    refused = refusals.get(place_key(p))
    if refused is not None and (rank is None or rank <= int(refused)):
        return False
    lv = p.get("level")
    return not lv or (level is not None and level > 0 and lv <= level + int(cfg.get("above", 5)))


def choose(found: list[dict[str, Any]], level: int | None, rank: int | None,
           cfg: dict[str, Any], trip: Callable[[dict[str, Any]], float] | None = None) -> dict[str, Any] | None:
    """The place to gather at: the one the player named, else the highest-level area the
    character can take, the player's own before the known ones, and among those alike the
    shortest trip (trip: its cost from where we stand) - a lake or a mine has a place by each way
    in from a town, and the one by the town we are in is the one to take."""
    want = (cfg.get("place") or "").strip().lower()
    if want:
        named = [p for p in found if p["label"].lower() == want]
        if named:
            return next((p for p in named if usable(p, level, rank, cfg) or p["source"] == "mine"), None)
    if level_missing(found, level):
        return None
    ok = [p for p in found if usable(p, level, rank, cfg)]
    if not ok:
        return None

    def rank_of(p: dict[str, Any]) -> tuple[int, bool]:
        return p.get("level") or 0, p["source"] == "mine"
    best = max(rank_of(p) for p in ok)
    alike = [p for p in ok if rank_of(p) == best]
    if trip is None or len(alike) == 1:
        return alike[0]
    return min(alike, key=trip)            # (min keeps the list's order on a tie)


def level_missing(found: list[dict[str, Any]], level: int | None) -> bool:
    """No place can be chosen only because the character's level isn't known (choose() asks for it as
    soon as one place has a level)."""
    return not level and any(p.get("level") for p in found)


def trip_cost(b: Bot) -> Callable[[dict[str, Any]], float]:
    """A place's trip cost from where we stand (travel.plan's), math.inf when no way is found."""
    mid = b.map_id()
    me = b.me()
    here = (float(me.get("x", 0)), float(me.get("y", 0)))
    seen: dict[str, float] = {}

    def cost(p: dict[str, Any]) -> float:
        key = place_key(p)
        if key not in seen:
            try:
                legs, c = travel.plan(mid, here, int(p["map"]), (int(p["x"]), int(p["y"])), with_cost=True)
                seen[key] = float(c) if legs and c is not None else math.inf
            except (KeyError, ValueError, IndexError, TypeError):
                seen[key] = math.inf
        return seen[key]
    return cost


def refuse(b: Bot, cfg: dict[str, Any], p: dict[str, Any], rank: int | None) -> None:
    """Remember a place that didn't take us, for this rank, in the profile."""
    # a new dict: the one from DEFAULTS is shared by every settings made from them, and writing
    # into it carried one refused place into every later run (and test)
    cfg["refused"] = {**(cfg.get("refused") or {}), place_key(p): -1 if rank is None else rank}
    _save(b, REFUSED_KEY, {**refusals(b.p), place_key(p): -1 if rank is None else rank})


def _save(b: Bot, key: str, value: object) -> None:
    """One profile key saved (the profile is written key by key: the player's settings stay as they are)."""
    b.p[key] = value
    save = getattr(b, "save_profile", None)
    if save:
        save(b.p)


# ---------------------------------------------------------------------------------------- the game's answers
def _ms(b: Bot) -> int:
    return int(b.clock.time() * 1000)


def own_casts(b: Bot, skill: str, since: int, me: int | None) -> list[dict[str, Any]]:
    """Our own casts of the skill since a moment (ms): the game gathering for us. me: our id."""
    r = b.a.json("casts %d" % since)
    if not json.is_object(r) or "error" in r:
        return []
    casts: list[dict[str, Any]] = r.get("casts", [])
    return [c for c in casts if c.get("skill") == skill and (me is None or c.get("caster") == me)]


def actions(b: Bot) -> int:
    """How many requests acting in the game the link has sent (link.ACTION_VERBS): one more than
    a moment ago means the bot pressed, used or cast something, which stops a gathering skill."""
    n: object = getattr(b.a, "actions", 0)
    return n if isinstance(n, int) else 0


def said(b: Bot, since: int) -> list[str]:
    """What the game said (IN op=60) since a moment (ms): "lack of vitality", "overweight"..."""
    r = b.a.json("said %d" % since)
    if not json.is_object(r) or "error" in r:
        return []
    lines: list[dict[str, Any]] = r.get("said", [])
    return [s.get("text", "") for s in lines]


def bag_load(b: Bot, force: bool = False) -> tuple[int, int] | None:
    """(load, most it takes) of the bag, when the sheet says (read now and then, or now: force)."""
    sheet: dict[str, Any] = b.refresh_sheet(force=force) or {}
    if sheet.get("maxload", 0) > 0 and sheet.get("load", -1) >= 0:
        b.load_share = 100.0 * sheet["load"] / sheet["maxload"]   # the sheet is read sooner near full
        return int(sheet["load"]), int(sheet["maxload"])
    return None


def bag_full(b: Bot, at: float | None = None) -> bool:
    """Full while gathering: past the profile's bag_full_at percent, or past `at` (the game's own
    "overweight" ends it too)."""
    got = bag_load(b)
    limit = b.p.get("bag_full_at", 100) if at is None else at
    return got is not None and 100.0 * got[0] / got[1] >= limit


def vitality(b: Bot, force: bool = False, *, max_age: int | None = None) -> float | None:
    """Vitality left from the character sheet, or None if unknown or older than max_age seconds."""
    sheet = b.refresh_sheet(force=force) or {}
    if max_age is not None and sheet.get("age", 0) > max_age:
        return None
    v = sheet.get("vitality")
    return float(v) if v is not None and v >= 0 else None


def used_up(b: Bot) -> bool:
    """The sheet says Vitality is down to nothing: the game would only say "lack of vitality" (a
    sheet that shows no Vitality, an older agent's, is no proof)."""
    v = vitality(b, force=True)
    return v is not None and v <= 0


def vitality_kept(b: Bot, cfg: dict[str, Any], force: bool = False) -> float | None:
    """The Vitality left when it is down to the player's stop mark (stop_vitality), else None."""
    mark = float(cfg.get("stop_vitality") or 0)
    if mark <= 0:
        return None
    v = vitality(b, force)
    if v is None and not getattr(b, "said_no_vitality", False):
        b.said_no_vitality = True
        b.log(_("the character sheet shows no Vitality yet (restart the game so it loads the new agent) - "
                "gathering until it runs out"), speak=True)
    return v if v is not None and v <= mark else None


def no_room(b: Bot, cfg: dict[str, Any]) -> tuple[int, int] | None:
    """Looked at before setting out to gather: (load, most) when less than free_load is left, the
    safe room for a gathering trip; None when there is room (or the sheet can't be read)."""
    got = bag_load(b, force=True)
    if got is None or got[1] - got[0] >= int(cfg.get("free_load", 1000)):
        return None
    return got


def warn_full(b: Bot, got: tuple[int, int]) -> str:
    msg = _("the bag is full: load {load} of {max}", load=got[0], max=got[1])
    b.log(msg, speak=True)
    return msg


# ---------------------------------------------------------------------------------------- starting
START = r"(?i)^\s*start\b"


def start(b: Bot, skill: str) -> bool:
    """Start the skill from the bag's Profession skills panel: the cursor onto it, the use key
    (its menu: "Start <skill>"), then "Confirm". From then on the game goes on by itself until it
    is stopped: by any action or fight key, an item used, a move (outside, a potion or a fight
    does; it is started again after) - and by the use key on the skill itself, which stops a skill
    that is going without asking anything (seen in the game). So no menu after the key means it
    was going and the key stopped it: the key once more brings the question. The game has no
    menu to stop a skill. True when the game took the start (whether it casts is seen from the
    casts that follow)."""
    sk = b.a.json("mem skills")
    rows: list[dict[str, Any]] = (sk.get("profession") or []) if json.is_object(sk) else []
    index = next((i for i, r in enumerate(rows) if r.get("name") == skill), None)
    if index is None:
        return False
    b.close_dialogs()
    b.close_text_box()
    if not b.panel_cursor(PANEL, index, len(rows)):
        return False
    use = b.p.get("use_key") or "rctrl"
    going = bool(own_casts(b, skill, _ms(b) - STILL_GOING, b.me().get("id")))
    b.key(use)
    d = b.wait_dialog(1.5)
    if (not d or not d.get("top")) and going:
        b.log(_("{skill} was still going and the key stopped it - pressing it again", skill=_(skill)))
        b.key(use)
        d = b.wait_dialog(1.5)
    elif not d or not d.get("top"):
        d = b.wait_dialog(1.5)            # a slow game: its menu may still come
    if not d or not d.get("top"):
        return False
    if b.find_entry(d["top"], START) is None:
        b.note_dialog(d, "starting %s" % skill)
        b.close_dialogs()                 # not the skill's question: not ours
        return False
    b.choose(START)
    for _i in range(2):                   # "Confirm" (and an "are you sure?", if the game asks)
        d = b.wait_dialog(1.5)
        if not d or not d.get("top") or b.find_entry(d["top"], CONFIRM) is None:
            break
        b.choose(CONFIRM)
    b.close_dialogs()
    return True


def gather_here(b: Bot, cfg: dict[str, Any], skill: str, place: dict[str, Any] | None,
                end_at: float | None) -> str:
    """Gather where we stand until something ends it. place: the outside place, None in a gang's
    area. A gang's area is left to the game for its half hour: started, and only watched for its
    end (no potions, no fights there: a key would stop the gathering). Outside, monsters come: the
    bot looks after itself the whole time - potions, heals - keeps the player's pet out and looked
    after as farming does (it helps kill what comes), fights whatever attacks it or the pet, walks
    back onto the spot and starts again. A pet summoned or given a potion stops the gathering for a
    moment, as our own potions do: it is started again when the casts stop.
    Returns why it ended: "vitality", "kept" (outside, down to the player's Vitality mark), "full",
    "time", "left" (we are on another map: the gang's half hour is over, or we died), "refused"
    (outside: the game never started it here), "unstarted" (outside: the bot itself couldn't start it
    from the bag - no fault of the place), "lost" (pushed off the place and couldn't walk back) or
    "stuck" (still in a gang's area after AREA_MOST seconds). In a gang's area the game always lets
    the skill work: a start that brings nothing is tried again every RETRY_INSIDE seconds instead of
    giving up the half hour bought."""
    mid = b.map_id()
    said_from = _ms(b)
    seen_from = said_from - STILL_GOING    # a skill still going (a run taken up again) is left alone
    last_cast = None
    starts = _Starts()
    casts = 0
    acted = actions(b)
    began = b.clock.time()
    me_id = b.me().get("id")
    b.log(_("{skill} at {where}", skill=_(skill), where=place["label"] if place else atlas.label(mid)))
    while True:
        b.check()
        now = b.clock.time()
        # (first: a cast and the end of gathering in the same look both count)
        if me_id is None:
            me_id = b.me().get("id")          # (not known yet: other players' casts are none of ours)
        got = own_casts(b, skill, seen_from, me_id)
        seen_from = _ms(b)
        if got:
            casts += len(got)
            b.gather_casts = getattr(b, "gather_casts", 0) + len(got)
            last_cast = now
            starts.cast()
        why = _over(b, mid, place, now, began, end_at)
        if why:
            return why
        _tend(b, place)
        if place is not None and smith.now(b):
            return "repair"                   # outside only: to the blacksmith and back
        why = _stop_reason(b, cfg, place, said_from)
        said_from = _ms(b)
        if why:
            return why
        if place is not None and b.attackers():   # at us or at our pet
            b.fight_back()
            last_cast, starts.tries = None, 0
            if not _back_to(b, place):
                return "lost"
            continue
        if actions(b) != acted:
            # we did something in the game (a potion, the pet, a fight): that stopped the skill, so
            # it starts again now instead of after QUIET seconds of nothing gathered - and a start
            # cut short this way isn't the place refusing us
            if last_cast is not None:
                b.log(_("{skill} stopped by what the bot just did - starting it again", skill=_(skill)))
            last_cast, starts.tries, starts.at = None, 0, -math.inf
        if starts.due(now, last_cast):
            why = starts.given_up(b, skill, place is None)
            if why:
                return why
            if casts and last_cast is not None:
                b.log(_("{skill} stopped - starting it again", skill=_(skill)))
            starts.press(b, skill, now)
            acted = actions(b)            # our own start's keys are no stop
            continue
        acted = actions(b)
        b.sleep(LOOK)


@dataclass
class _Starts:
    """The starts of one gather_here: those the game took that brought no cast (tries: the place's
    answer), and those of ours that never got the game's question (fails: the bag's panel, a menu
    that didn't come - nothing about the place). gap: the seconds between two starts."""
    tries: int = 0
    fails: int = 0
    at: float = -math.inf
    gap: float = START_WAIT

    def cast(self) -> None:
        self.tries, self.fails, self.gap = 0, 0, START_WAIT

    def due(self, now: float, last_cast: float | None) -> bool:
        return (last_cast is None or now - last_cast > QUIET) and now - self.at > self.gap

    def given_up(self, b: Bot, skill: str, inside: bool) -> str | None:
        """Outside, STARTS of either kind end it ("refused" / "unstarted"); in a gang's area, where the
        game always lets the skill work, it goes on, a start every RETRY_INSIDE seconds."""
        if self.tries < STARTS and self.fails < STARTS:
            return None
        if not inside:
            return "refused" if self.tries >= STARTS else "unstarted"
        if self.gap != RETRY_INSIDE:
            b.log(_("{skill} doesn't start in the gang's area - trying again every {n} seconds "
                    "until its half hour ends", skill=_(skill), n=int(RETRY_INSIDE)), speak=True)
        self.tries, self.fails, self.gap = 0, 0, RETRY_INSIDE
        return None

    def press(self, b: Bot, skill: str, now: float) -> None:
        self.at = now
        if start(b, skill):
            self.tries += 1
        else:
            self.fails += 1


def _over(b: Bot, mid: int, place: dict[str, Any] | None, now: float, began: float,
          end_at: float | None) -> str | None:
    """The time, the map or a gang area's longest stay ending gathering now."""
    if end_at is not None and now >= end_at:
        return "time"
    if b.map_id() != mid:
        return "left"
    if place is None and now - began >= AREA_MOST:
        return "stuck"
    return None


def _tend(b: Bot, place: dict[str, Any] | None) -> dict[str, Any]:
    """Outside: potions and heals as in any fight, the pet out and looked after (it helps with what
    comes); in a gang's area only a death is seen to. The snapshot read."""
    snap = b.snap()
    if place is not None or snap["self"].get("hp", 1) <= 0:
        b.look_after(snap["self"])
    if place is not None:
        pets.keep_out(b)
        pets.look_after(b, snap)
    return snap


def _stop_reason(b: Bot, cfg: dict[str, Any], place: dict[str, Any] | None, said_from: int) -> str | None:
    """What ends gathering now, if anything: the game saying Vitality ran out or the bag is too
    heavy (since said_from), the bag past bag_full_at (in a gang's area only a bag at its whole load:
    leaving there gives up the rest of the half hour bought, and the skill goes on until "overweight"),
    or - outside - the Vitality the player keeps."""
    for line in said(b, said_from):
        if VITALITY.search(line):
            return "vitality"
        if OVERWEIGHT.search(line):
            return "full"
    if bag_full(b, None if place is not None else 100):
        return "full"
    if place is not None and vitality_kept(b, cfg) is not None:
        return "kept"
    return None


def _back_to(b: Bot, place: dict[str, Any]) -> bool:
    """After a fight: back onto the place's own cell (a step off it may be out of the water)."""
    me = b.me()
    if b.map_id() == int(place["map"]) and math.hypot(me["x"] - place["x"], me["y"] - place["y"]) <= 1.5:
        return True
    try:
        b.travel(int(place["map"]), (int(place["x"]), int(place["y"])))
    except Stopped as e:
        if b.stop_event.is_set() or getattr(e, "final", False):
            raise
        b.log(_("couldn't get back to {place}: {why}", place=place["label"], why=e))
        return False
    beasts.off(b)          # the way back may have put the Swift one on: its skills are off
    return True


# ---------------------------------------------------------------------------------------- the gang's area
def gangs(cfg: dict[str, Any]) -> list[str]:
    """The gangs to gather in, in the player's order: "" is the character's own gang, else a
    gang's name. Each once, whatever the list says."""
    out: list[str] = []
    for g in cfg.get("gangs") or [""]:
        g = " ".join(str(g or "").split())
        if g.lower() not in [x.lower() for x in out]:
            out.append(g)
    return out


def _available_gangs(b: Bot, cfg: dict[str, Any]) -> list[str]:
    planned = gangs(cfg) if cfg.get("gang", True) else []
    if "" in planned and crafting.is_gangless(b):
        return [gang for gang in planned if gang]
    return planned


def gang_name(gang: str) -> str:
    return gang or _("our own gang")


def _gang_key(gang: str) -> str:
    """The gang's entry in the chores' done list: each gang's area is entered once a game day."""
    return GANG_DONE + (":" + _norm(gang) if gang else "")


def gang_done_today(b: Bot, gang: str = "") -> dict[str, Any] | None:
    return chores.done_today(chores.who(b)).get(_gang_key(gang))


def _dear_key(gang: str, skill: str) -> str:
    """A gang's area found dearer than the player's limit, in the chores' day list: its fee is the gang's
    for the day (70,000 and 90,000 seen), so later runs don't walk there again only to read it."""
    return "_gang_fee:%s:%s" % (_norm(gang), skill.lower())


def _note_dear(b: Bot, gang: str, skill: str, fee: int, limit: int) -> None:
    try:
        chores.put(chores.who(b), _dear_key(gang, skill), {"fee": fee, "limit": limit})
    except OSError:
        pass                      # (not kept: the next run reads the fee again)


def too_dear_today(b: Bot, cfg: dict[str, Any], gang: str, skill: str) -> str | None:
    """Why this gang's area is left today: found dearer than the limit, and the limit not changed since."""
    seen: object = chores.done_today(chores.who(b)).get(_dear_key(gang, skill))
    if not json.is_object(seen):
        return None
    fee, limit = seen.get("fee"), int(cfg.get("gang_fee_max", 0))
    if seen.get("limit") != limit or not isinstance(fee, int) or fee <= limit:
        return None
    return _("the gang's area costs {fee} arnebia, more than your limit of {max}", fee=fee, max=limit)


def _day(b: Bot) -> dict[str, Any]:
    return chores.done_today(chores.who(b))


def _put_day(b: Bot, key: str, value: object) -> None:
    try:
        chores.put(chores.who(b), key, value)
    except OSError:
        pass                      # (not kept: the next run reads it again)


def _norm(gang: str) -> str:
    return " ".join(gang.split()).lower()


THIN_FOR = 2 * 3600.0     # seconds an area found under the player's saturation is left: it fills up again


def _thin_key(gang: str, skill: str) -> str:
    """A gang's area found under the player's saturation, in the day list (as a fee above the limit)."""
    return "_gang_saturation:%s:%s" % (_norm(gang), skill.lower())


def too_thin_today(b: Bot, cfg: dict[str, Any], gang: str, skill: str) -> str | None:
    """Why this gang's area is left now: found under the player's saturation in the last THIN_FOR seconds
    (a saturation goes down as players gather and fills up again), the minimum not changed since."""
    seen: object = _day(b).get(_thin_key(gang, skill))
    if not json.is_object(seen):
        return None
    sat, least, at = seen.get("saturation"), float(cfg.get("gang_min_saturation", 0)), seen.get("at")
    if seen.get("least") != least or not isinstance(sat, (int, float)) or sat >= least:
        return None
    if not isinstance(at, (int, float)) or not 0 <= b.clock.time() - at < THIN_FOR:
        return None
    return _("the gang's area is under your {least}% saturation ({sat}%)", least=f"{least:g}", sat=f"{sat:g}")


MISSES = 2                # a gang the Gang Entrance's lists didn't have in this many runs today: left for the day


def _missing_key(gang: str) -> str:
    return "_gang_missing:%s" % _norm(gang)


def _note_missing(b: Bot, gang: str) -> None:
    """The Gang Entrance's lists didn't have the gang: counted once a run (a list page that didn't come
    twice in one run - its levels read, then the visit - is no proof)."""
    counted: set[str] = b.__dict__.setdefault("gangs_missing", set())
    if _norm(gang) in counted:
        return
    counted.add(_norm(gang))
    n: object = _day(b).get(_missing_key(gang))
    _put_day(b, _missing_key(gang), (n if isinstance(n, int) else 0) + 1)


def missing_today(b: Bot, gang: str) -> str | None:
    """Why a gang by name is left today: the Gang Entrance's lists didn't have it MISSES times (a list
    page that didn't come once is no proof, a name that isn't there twice is)."""
    if not gang:
        return None
    n: object = _day(b).get(_missing_key(gang))
    if not isinstance(n, int) or n < MISSES:
        return None
    return _("the Gang Entrance lists no gang called {gang}", gang=gang)


def _area_key(gang: str, skill: str) -> str:
    return "%s|%s" % (_norm(gang), skill)


def _areas(cfg: dict[str, Any]) -> dict[str, Any]:
    areas: object = cfg.get("areas")
    return dict(areas) if json.is_object(areas) else {}


def _learn_area(b: Bot, cfg: dict[str, Any], gang: str, skill: str, row: dict[str, Any]) -> None:
    """Keep what a gang's area entrance said (its level, or that the gang has none for the skill) in the
    profile, for the next days: a level changes only when the gang builds its area up."""
    areas = _areas(cfg)
    row = dict(row, seen=daily.game_day())
    if areas.get(_area_key(gang, skill)) == row:
        return
    areas[_area_key(gang, skill)] = row
    cfg["areas"] = areas          # a new dict: never the one config() made
    mine: object = b.p.get(AREAS_KEY)
    _save(b, AREAS_KEY, {**(dict(mine) if json.is_object(mine) else {}), _area_key(gang, skill): row})


def _days_since(day: object) -> float:
    try:
        then = dt.date.fromisoformat(str(day))
        return (dt.date.fromisoformat(daily.game_day()) - then).days
    except ValueError:
        return math.inf


def known_area(cfg: dict[str, Any], gang: str, skill: str) -> dict[str, Any] | None:
    """What was last read at this gang's area entrance for the skill, while still fresh (RECHECK_DAYS)."""
    row: object = _areas(cfg).get(_area_key(gang, skill))
    if not json.is_object(row) or _days_since(row.get("seen")) >= RECHECK_DAYS:
        return None
    return row


def no_area(cfg: dict[str, Any], gang: str, skill: str) -> str | None:
    """Why this gang is left: it was found without an area for the skill, a few days ago at most."""
    row = known_area(cfg, gang, skill)
    none: object = (row or {}).get("none")
    if row is None or not isinstance(none, int) or none < MISSES:
        return None             # (seen once is no proof: an entrance not seen in time is no area missing)
    return _("the gang has no {npc} (seen {day})", npc=SKILLS[skill]["entrance"], day=row.get("seen"))


def _unsure_key(gang: str, skill: str) -> str:
    """Looks round a gang's hall that couldn't reach both its area spots, today."""
    return "_gang_unsure:%s:%s" % (_norm(gang), skill.lower())


def _tired_key(gang: str, skill: str) -> str:
    """A gang's area with an entry fee, left today for too little Vitality (its fee)."""
    return "_gang_tired:%s:%s" % (_norm(gang), skill.lower())


def too_tired_today(b: Bot, gang: str, skill: str) -> str | None:
    """Why this gang's area is left now: it asks a fee, and Vitality (it only goes down in a day) is still
    under FEE_VITALITY_LEAST."""
    fee: object = _day(b).get(_tired_key(gang, skill))
    if not isinstance(fee, int) or not fee:
        return None
    v = vitality(b)
    if v is None or v >= FEE_VITALITY_LEAST:
        return None
    return _("only {n} Vitality left: not paying {fee} arnebia for a few minutes in the gang's area",
             n=f"{v:g}", fee=fee)


def skip_today(b: Bot, cfg: dict[str, Any], gang: str, skill: str) -> str | None:
    """Why this gang's area isn't walked to now, read before anything is done for it (a sale first
    included): a fee or a saturation found earlier today, a gang no list had, a gang without the area,
    a fee for too little Vitality."""
    return (too_dear_today(b, cfg, gang, skill) or too_thin_today(b, cfg, gang, skill)
            or missing_today(b, gang) or no_area(cfg, gang, skill) or too_tired_today(b, gang, skill))


def _into_gang(b: Bot, gang: str) -> None:
    """Into a gang's base where its production area entrances stand (both halls have them): our own
    gang's inner hall, or the gang named `gang`, found by name at the Gang Entrance ("Allied gangs",
    then "all gangs"), which takes us straight into its outer hall - the only one open to those who
    aren't its members. Already in that gang's base: we stay - our own gang's outer hall too, when we
    know it is ours (its members go in from either hall, seen 2026-12-11)."""
    if not gang:
        mine = crafting.own_gang(b)
        if mine and crafting.same_name(crafting.base_gang(b), mine):
            return
        chores.inner_hall(b)
        return
    if crafting.same_name(crafting.base_gang(b), gang):
        return
    b.close_dialogs()
    town.visit(b, "gang_entrance")
    mid = b.map_id()        # before the pick: choosing another gang can take us straight into its base
    listed = b.find_entry(b.dialog().get("top"), crafting.GANG_LISTS[1]) is not None
    if not crafting.pick_at_entrance(b, gang):
        if listed:          # the lists were there and didn't have it (not a menu that never came)
            _note_missing(b, gang)
        raise Stopped(_("the Gang Entrance lists no gang called {gang}", gang=gang))
    d = None if b.map_id() != mid else b.wait_dialog(2.0)
    # (never "inner hall": the Gang Entrance's is ours)
    for hall in (r"(?i)outer\s+hall", r"(?i)^\s*enter\b(?!.*\binner\b)"):
        if d and d.get("top") and b.find_entry(d["top"], hall) is not None:
            b.choose(hall)
            break
    if b.map_id() == mid:
        chores.confirm(b)
    if (b.map_id() == mid and not b.wait_map_change(mid, 15)) or not crafting.in_gang(b):
        b.close_dialogs()
        raise Stopped(_("couldn't get into the gang {gang}'s base", gang=gang))
    here = crafting.base_gang(b)
    if here and not crafting.same_name(here, gang):
        # (the base's map is its style: only its name tells the gangs apart)
        raise Stopped(_("the Gang Entrance led to {now}, not the gang {gang}", now=here, gang=gang))


SPOT_NEAR = 10.0          # cells from an area spot that count as having looked there


def _entrance(b: Bot, cfg: dict[str, Any], name: str) -> tuple[tuple[float, float] | None, bool]:
    """Where the gang area's entrance stands in the part of the base we are in: in sight, else at
    one of the two area spots (the nearer first). (its cell or None, whether None is sure: both of
    this hall's spots were reached and nothing stood there - a walk that didn't get there, or a spot
    that can't be walked to, is no proof the gang hasn't the area)."""
    npc = b.find_npc(name)
    looked = True
    if npc is None:
        me = b.me()
        # this hall's two spots only: the other hall has the same two areas, and the inner hall's
        # door to the outer one is one-way (in again only by the Gang Entrance)
        hall = [s for s in AREA_SPOTS if (s[1] < HALLS_MEET) == (me["y"] < HALLS_MEET)]
        spots = [s for s in hall if crafting.reachable_cell(b, s)]
        looked = len(spots) == len(hall) > 0
        spots.sort(key=lambda s: math.hypot(s[0] - me["x"], s[1] - me["y"]))
        for spot in spots:
            b.walk_to(spot, near=lambda _me: b.find_npc(name) is not None)
            npc = b.find_npc(name)
            if npc is not None:
                break
            at = b.me()
            looked = looked and math.hypot(at["x"] - spot[0], at["y"] - spot[1]) <= SPOT_NEAR
    if npc is None:
        return None, looked
    return (float(npc["x"]), float(npc["y"])), True


def gang_area(b: Bot, cfg: dict[str, Any], skill: str, check_only: bool = False,
              gang: str = "", note: bool | None = None) -> tuple[bool, str, bool]:
    """Into a gang's production area for the skill (gang: "" our own, else that gang by name),
    through its entrance in the base. (in, what happened, whether today's visit there is over: in,
    or the game itself said no). check_only reads the entrance's menu and enters nothing."""
    name = SKILLS[skill]["entrance"]
    _into_gang(b, gang)
    cell, sure = _entrance(b, cfg, name)
    if cell is None:
        return _not_found(b, cfg, gang, skill, sure, check_only)
    if not check_only and b.approach(name, cell) is not None:
        # off the fusion beast here, beside the entrance: inside, the seconds it takes would come out
        # of the area's half hour, and gathering starts the moment we land
        beasts.off(b)
    if not b.talk(name, cell):
        return False, _("couldn't talk to the {npc}", npc=name), False
    b.wait_dialog(3.0)
    text = town.menu_text(b)
    area = AREA_LINE.search(text)
    fee_m = FEE.search(text)
    fee = int(fee_m.group(1)) if fee_m else 0
    about = _("level {level}, saturation {sat}%, entry {fee} arnebia",
              level=area.group(1) if area else "?", sat=area.group(2) if area else "?", fee=fee)
    if b.find_entry(b.dialog().get("top"), r"^\s*Enter\s*$") is None:
        b.note_dialog(b.dialog(), "gang area entrance")
        b.close_dialogs()
        return False, _("the {npc} offers no way in ({about})", npc=name, about=about), True
    if area:
        _learn_area(b, cfg, gang, skill, {"level": int(area.group(1))})
    least = float(cfg.get("gang_min_saturation", 0))
    if area and float(area.group(2)) < least:
        b.close_dialogs()
        if (not check_only) if note is None else note:   # (the player's Check changes nothing a run does later)
            _put_day(b, _thin_key(gang, skill),
                     {"saturation": float(area.group(2)), "least": least, "at": b.clock.time()})
        return False, _("the gang's area is under your {least}% saturation ({about})",
                        least=f"{least:g}", about=about), False
    if check_only:
        b.close_dialogs()
        return False, _("the gang's area: {about}", about=about), False
    no_fee = _wont_pay(b, cfg, gang, skill, fee)
    if no_fee:
        b.close_dialogs()
        return False, no_fee, False
    mid = b.map_id()
    since = _ms(b)
    b.choose(r"^\s*Enter\s*$")
    chores.confirm(b)
    if not b.wait_map_change(mid, 15):
        b.close_dialogs()
        why = "; ".join(said(b, since)) or _("no reason given")
        return False, _("the gang's area didn't let us in: {why}", why=why), True
    return True, about, True


def _not_found(b: Bot, cfg: dict[str, Any], gang: str, skill: str, sure: bool,
               check_only: bool) -> tuple[bool, str, bool]:
    """gang_area's answer when the entrance wasn't found. Sure (both of the hall's spots looked at): the
    gang hasn't the area, counted once a game day (no_area). Not sure: no proof of anything, but after
    MISSES such looks today the day's visit is over (a spot that can never be reached)."""
    name = SKILLS[skill]["entrance"]
    if not sure:
        n: object = _day(b).get(_unsure_key(gang, skill))
        tries = (n if isinstance(n, int) else 0) + (0 if check_only else 1)
        if not check_only:
            _put_day(b, _unsure_key(gang, skill), tries)
        return False, _("couldn't look for the {npc} all over the hall", npc=name), tries >= MISSES
    seen = known_area(cfg, gang, skill) or {}
    before = seen.get("none")
    count = before if isinstance(before, int) else 0
    if seen.get("seen") != daily.game_day() or not count:
        count += 1                    # once a game day at most (a Check only and a run the same day: once)
    _learn_area(b, cfg, gang, skill, {"none": count})
    return False, _("the gang has no {npc}", npc=name), True


def _wont_pay(b: Bot, cfg: dict[str, Any], gang: str, skill: str, fee: int) -> str | None:
    """Why the entry fee isn't given: above the player's limit (kept for the day), not enough arnebia above
    the reserve, or too little Vitality left for it to be worth it (kept while Vitality stays that low)."""
    limit = int(cfg.get("gang_fee_max", 0))
    if fee > limit:
        _note_dear(b, gang, skill, fee, limit)
        return _("the gang's area costs {fee} arnebia, more than your limit of {max}", fee=fee, max=limit)
    if fee and crafting.spare_arnebia(b) < fee:
        return _("not enough arnebia above your reserve for the gang area's {fee} arnebia", fee=fee)
    v = vitality(b) if fee else None
    if v is not None and v < FEE_VITALITY_LEAST:     # a fee for a few minutes' gathering: not worth it
        _put_day(b, _tired_key(gang, skill), fee)
        return _("only {n} Vitality left: not paying {fee} arnebia for a few minutes in the gang's area",
                 n=f"{v:g}", fee=fee)
    return None


# ---------------------------------------------------------------------------------------- the run
def disposes(cfg: dict[str, Any]) -> bool:
    """What is gathered leaves the bag: sold at the buyer or put in the storehouse."""
    return bool(cfg.get("store") or cfg.get("sell", True))


def _sell(b: Bot, cfg: dict[str, Any], skill: str) -> int:
    """What is gathered: into the storehouse (store), else sold at the buyer (sell), else kept."""
    if cfg.get("store"):
        return _store(b, skill)
    if not cfg.get("sell", True):
        return 0
    try:
        return town.sell_collection(b, (kind_of(skill),), run_only=True)
    except Stopped as e:
        if b.stop_event.is_set() or getattr(e, "final", False):
            raise
        b.log(_("couldn't sell the collection: {why}", why=e), speak=True)
        return 0


def _collection(b: Bot, skill: str) -> list[tuple[str, int]]:
    """[(name, how many)] of the bag's items of the skill's kind: by the item's name, or because the
    game has shown that kind's buyer buying it ("Butterfly shell" is no fish by its name)."""
    from .. import knowledge
    kind = kind_of(skill)
    role = town.COLLECTION_BUYERS[kind]
    buyers = {n["name"] for n in knowledge.data().get("npcs", []) if n.get("role") == role}
    held: dict[str, int] = {}
    for r in b.bag_rows():
        name = r.get("name")
        if not r.get("count") or not name:
            continue
        if name in held or knowledge.category(name) == kind or any(t[1] in buyers for t in knowledge.traders(name, "buy")):
            held[str(name)] = held.get(str(name), 0) + int(r["count"])
    return list(held.items())


def _to_dispose(b: Bot, skill: str) -> list[tuple[str, int]]:
    """[(name, how many)] of _collection that the run may sell or store: what it picked up, as far as
    only_this_run says (town.cut_to_run). What stays in the bag is said, once for each kind of item in
    a run - and a bag that can't be read now gives only the items with a rule you chose, and says
    that (aloud once in a run)."""
    todo, held, readable = town.cut_to_run(b, _collection(b, skill))
    town.kept_in_bag(b, held)
    if not readable:
        town.bag_unread_note(b)
    return todo


def _holding(b: Bot, skill: str) -> bool:
    """The bag holds something of the skill's kind that the run may sell or store (_to_dispose): what
    stays in it as not picked up this run is no reason for a trip to the buyer."""
    return bool(_to_dispose(b, skill))


def _store(b: Bot, skill: str) -> int:
    """Put what is gathered into the nearest storehouse - what the run picked up, with only_this_run
    on (_to_dispose). What it won't take stays in the bag (said); nothing is sold instead. How many
    items went in."""
    stored = 0
    for name, n in _to_dispose(b, skill):
        try:
            stored += town.deposit(b, name, n) or 0
        except Stopped as e:
            if b.stop_event.is_set() or getattr(e, "final", False):
                raise
            b.log(_("couldn't put {item} in the storehouse: {why}", item=name, why=e), speak=True)
            break                         # the storehouse itself failed: not once per item
    if stored:
        b.log(_("put {n} gathered items in the storehouse", n=stored))
    return stored


def check(b: Bot, cfg: dict[str, Any], skill: str, rank: int | None, level: int | None) -> list[str]:
    """What a run would do, walking only to read the gang area's entrance."""
    notes = [_("{skill}, {rank}; character level {level}", skill=_(skill), rank=rank_name(rank),
               level=level or "?")]
    for gang in _available_gangs(b, cfg):
        done = gang_done_today(b, gang)
        if done:
            notes.append(_("{gang}: already today ({note})", gang=gang_name(gang), note=done.get("note", "")))
            continue
        try:
            notes.append(_("{gang}: {about}", gang=gang_name(gang),
                           about=gang_area(b, cfg, skill, check_only=True, gang=gang)[1]))
        except Stopped as e:
            if b.stop_event.is_set() or getattr(e, "final", False):
                raise
            notes.append(_("{gang}: {about}", gang=gang_name(gang), about=e))
        b.close_dialogs()
    if cfg.get("outside", True):
        found = places(cfg, skill)
        p = choose(found, level, rank, cfg, trip_cost(b))
        notes.append(_("outside: {place} (area level {level})", place=p["label"], level=p.get("level") or "?")
                     if p else
                     _("outside: no place chosen, the character level couldn't be read")
                     if level_missing(found, level) else
                     _("outside: no place for this character - add one where you stand"))
    if cfg.get("store"):
        notes.append(_("putting what is gathered in the nearest storehouse"))
    if not cfg.get("store") and (cfg.get("sell", True) or cfg.get("outside", True) and cfg.get("sell_before_outside")):
        role = town.COLLECTION_BUYERS[kind_of(skill)]
        from .. import knowledge
        notes.append(_("selling to the nearest {role}", role=role.replace("_", " "))
                     if knowledge.service_npcs(role) else _("no {role} known yet", role=role.replace("_", " ")))
    return notes


def run(b: Bot, cfg: dict[str, Any], check_only: bool = False) -> list[str]:
    """Gather as the settings say: the gang's area once a game day, then outside, selling the
    collection when the bag fills and at the end. Returns what happened, in a few lines."""
    skill, rank = read_skill(b)
    if skill is None:
        raise Stopped(_("this character has no gathering skill: learn Fishing, Mining or Collect Herbs "
                        "(one of them) from the gang's Guru Elder or Master Pepper"))
    if check_only:
        level = read_level(b) if cfg.get("outside", True) else None
        notes = check(b, cfg, skill, rank, level)
        b.log(_("gathering check: {notes}", notes="; ".join(notes)), speak=True)
        return notes
    b.log(_("gathering with {skill} ({rank})", skill=_(skill), rank=rank_name(rank)), speak=True)
    b.__dict__["gangs_missing"] = set()   # (a script gathering twice: each gather is a run of its own)
    if getattr(b, "bag_start", None) is None:
        town.note_bag_start(b)
    minutes = int(cfg.get("minutes") or 0)
    end_at = b.clock.time() + 60 * minutes if minutes else None
    notes: list[str] = []
    try:
        why = _gang_part(b, cfg, skill, end_at, notes)
    except AreaStuck as e:
        # still inside: no sale (its way is out first), the run's end tries the way out again
        notes.append(str(e))
        b.log(_("gathering finished: {notes}", notes="; ".join(notes)), speak=True)
        return notes
    if why not in ("vitality", "time", "full") and cfg.get("outside", True):
        why = _outside(b, cfg, skill, rank, read_level(b), end_at, notes)
    # Gathering is over: the way home - to the buyer, then wherever the run ends (finish) - is
    # walked like the walking assistant's: no stopping to fight, even what attacks us, riding the
    # Swift beast past it; potions still keep us up. Fights before, while gathering, as ever.
    b.home_after_gathering = b.kills
    if why != "unsold" and (getattr(b, "gather_casts", 0) or _holding(b, skill)):
        with homeward(b):
            _sell(b, cfg, skill)
    if why == "vitality":
        notes.append(_("Vitality is used up for today"))
    elif why == "kept":
        notes.append(_("stopped with {n} Vitality left, as you set", n=vitality(b) or cfg.get("stop_vitality")))
    elif why == "time":
        notes.append(_("{n} minutes are up", n=minutes))
    b.log(_("gathering finished: {notes}", notes="; ".join(notes) or _("nothing done")), speak=True)
    return notes


@contextmanager
def homeward(b: Bot) -> Generator[None, None, None]:
    """Inside: the walking assistant's rules (walk_only) - no fights, the Swift beast, potions."""
    was = b.walk_only
    b.walk_only = True
    try:
        yield
    finally:
        b.walk_only = was


def going_home(b: Bot) -> bool:
    """The run's last job was gathering (run() ended it) and nothing has been killed since - so a
    script that gathers and then farms ends with fights on its way home, as any farming run does."""
    mark = getattr(b, "home_after_gathering", None)
    return mark is not None and mark == b.kills


def _gang_part(b: Bot, cfg: dict[str, Any], skill: str, end_at: float | None, notes: list[str]) -> str:
    """The gangs' areas: the one the run starts in, then each planned one. Why it ended."""
    why = ""
    if b.map_id() in GANG_AREAS:
        # the run starts (or is taken up again) inside a gang's area: the rest of its half hour is
        # gathered here, not walked away from (a login again always stops the skill: started anew)
        b.log(_("already in a gang's area: {skill} here until its half hour ends", skill=_(skill)), speak=True)
        _mark_area_we_are_in(b, cfg)
        why = _inside(b, cfg, skill, end_at)
        notes.append(_("the gang's area we were in"))
        why = why if why in ("vitality", "time") else ""
    if why in ("vitality", "time"):
        return why
    planned = [gang for gang in _available_gangs(b, cfg) if not gang_done_today(b, gang)]
    if len(planned) > 1 and cfg.get("gang_prefer_level") and not used_up(b):
        planned = _by_level(b, cfg, skill, planned)       # (no walk to read levels with no Vitality to use)
    for gang in planned:
        if gang_done_today(b, gang):
            continue
        why = _gang_round(b, cfg, skill, end_at, notes, gang)
        if why in ("vitality", "time", "full"):
            break
    return why


def _gang_round(b: Bot, cfg: dict[str, Any], skill: str, end_at: float | None, notes: list[str],
                gang: str = "") -> str:
    """Today's visit to one gang's area. Why it ended ("" when we never got in). Whatever already
    says no (read earlier: a fee, a saturation, no such gang or area; no Vitality left) is looked at
    before anything is done for it - a sale first included."""
    skip = skip_today(b, cfg, gang, skill)
    if skip:                              # (no walk there again only to read it)
        about = _("{gang}: {about}", gang=gang_name(gang), about=skip)
        b.log(about)
        notes.append(about)
        return ""
    if used_up(b):
        b.log(_("Vitality is used up for today - no gang's area"), speak=True)
        return "vitality"
    v = vitality(b)
    if v is not None and v < HALF_HOUR_VITALITY:
        b.log(_("Vitality {n}: not enough for the whole half hour in the gang's area (about {need})",
                n=f"{v:g}", need=HALF_HOUR_VITALITY), speak=True)
    if disposes(cfg) and _holding(b, skill):
        _sell(b, cfg, skill)              # the half hour inside can't be left to sell and come back
    if not _room(b, cfg, skill, notes):
        return "full"
    try:
        entered, about, over = gang_area(b, cfg, skill, gang=gang)
    except Stopped as e:
        if b.stop_event.is_set() or getattr(e, "final", False):
            raise
        entered, about, over = False, str(e), False
    about = _("{gang}: {about}", gang=gang_name(gang), about=about)
    if over:
        chores.mark(chores.who(b), _gang_key(gang), about)
    if not entered:
        b.close_dialogs()
        b.log(about)
        notes.append(about)
        return ""
    beasts.off(b)                          # (off at the entrance already: only a beast put on since)
    why = _inside(b, cfg, skill, end_at)
    notes.append(about)
    return why if why in ("vitality", "time") else ""


def _inside(b: Bot, cfg: dict[str, Any], skill: str, end_at: float | None) -> str:
    """In a gang's area: gather until its half hour, Vitality or the time ends it, then out (to
    sell, or to gather outside) unless the half hour does it for us. Why gathering ended."""
    why = ""
    for _round in range(LEFT_MOST):
        try:
            why = gather_here(b, cfg, skill, None, end_at)
            break
        except Respawned:
            why = "left"
            break                          # back from a death outside the area: the half hour is lost
    if b.map_id() in GANG_AREAS and why not in ("vitality", "time"):
        # out (through the area's Teleportation circle) to sell or to gather outside; with Vitality or
        # the time used up we stay, and the way to the buyer, or the run's end, takes us out
        if why == "full":
            b.log(_("the bag is full - leaving the gang's area"), speak=True)
        elif why == "stuck":
            b.log(_("still in the gang's area after {n} minutes - leaving it", n=int(AREA_MOST // 60)), speak=True)
        if not b.leave_instance():
            b.log(_("couldn't leave the gang's area - waiting for its half hour to end"), speak=True)
            _wait_out(b)
    return why


class AreaStuck(Stopped):
    """Still in a gang's area after AREA_MOST seconds of waiting, its way out not taking us."""


def _wait_out(b: Bot) -> None:
    """Wait in a gang's area for the game to put us out (its half hour), AREA_MOST seconds at most.
    Potions only, no fights: whoever attacks there kills (another player, a gang's cannon in one shot,
    said by a player), and a key pressed there would only stop the skill."""
    end = b.clock.time() + AREA_MOST
    while b.map_id() in GANG_AREAS:
        b.check()
        if b.clock.time() >= end:
            raise AreaStuck(_("still in the gang's area after {n} minutes and its way out didn't take us",
                              n=int(AREA_MOST // 60)))
        b.look_after()
        b.sleep(5.0)


def _area_gang(b: Bot) -> str | None:
    """The gang whose production area we stand in, by the name the game gives the map ("Riverband
    industrial mine valley": the gang's name, then the area's); None when the name doesn't tell."""
    place: object = b.snap().get("map")
    live = " ".join(str(place.get("name") or "").split()) if json.is_object(place) else ""
    base = " ".join(atlas.name(b.map_id()).split())
    if not live or not base or not live.lower().endswith(" " + base.lower()):
        return None
    return live[: -len(base)].strip() or None


def _mark_area_we_are_in(b: Bot, cfg: dict[str, Any]) -> None:
    """A run that starts in a gang's area: today's visit there is marked for the gang the map names
    (our own gang's entry too when it is ours), so the plan doesn't walk to its entrance again."""
    gang = _area_gang(b)
    if gang is None:
        return
    note = _("{gang}: the area we were in", gang=gang)
    keys = {_gang_key(g) for g in gangs(cfg) if g and crafting.same_name(g, gang)}
    if crafting.same_name(crafting.own_gang(b), gang):
        keys.add(_gang_key(""))
    for key in sorted(keys):
        try:
            chores.mark(chores.who(b), key, note)
        except OSError:
            pass                          # (not kept: its entrance says so, at worst)


def _by_level(b: Bot, cfg: dict[str, Any], skill: str, planned: list[str]) -> list[str]:
    """The gangs, highest-level area first (gang_prefer_level), the list's order on a tie. A gang whose
    area's level isn't known yet is read first (its entrance only, nothing entered)."""
    for gang in planned:
        row = known_area(cfg, gang, skill)
        if (row and ("level" in row or row.get("none"))) or skip_today(b, cfg, gang, skill):
            continue
        try:
            gang_area(b, cfg, skill, check_only=True, gang=gang, note=True)
        except Stopped as e:
            if b.stop_event.is_set() or getattr(e, "final", False):
                raise
            b.log(_("{gang}: {about}", gang=gang_name(gang), about=e))
        b.close_dialogs()

    def level(gang: str) -> int:
        lv: object = (known_area(cfg, gang, skill) or {}).get("level")
        return lv if isinstance(lv, int) else -1
    ordered = sorted(planned, key=lambda gang: -level(gang))      # (sorted keeps the list's order on a tie)
    if ordered != planned:
        b.log(_("gangs' areas, highest level first: {gangs}",
                gangs=", ".join("%s (%s)" % (gang_name(g), level(g) if level(g) >= 0 else "?") for g in ordered)))
    return ordered


def _room(b: Bot, cfg: dict[str, Any], skill: str, notes: list[str]) -> bool:
    """Before setting out to gather: a look at the bag's load. With less than free_load left it
    says the bag is full, sells first when the player lets it, and looks again. False when there
    still isn't room."""
    got = no_room(b, cfg)
    if got is None:
        return True
    msg = warn_full(b, got)
    if disposes(cfg):
        _sell(b, cfg, skill)
        got = no_room(b, cfg)
        if got is None:
            return True
        msg = warn_full(b, got)
    notes.append(msg)
    return False


def _ready(b: Bot, cfg: dict[str, Any], skill: str, notes: list[str], end_at: float | None) -> str:
    """Verify the required sale, bag room, Vitality and time before setting out."""
    if cfg.get("sell_before_outside") and cfg.get("store"):
        _store(b, skill)                  # the storehouse wins: what was gathered isn't sold
    elif cfg.get("sell_before_outside"):
        try:
            town.sell_collection(b, (kind_of(skill),), require_empty=True, run_only=True)
        except Stopped as e:
            if b.stop_event.is_set() or e.final:
                raise
            message = _("Going outside was stopped: {why}", why=e)
            notes.append(message)
            b.log(message, speak=True)
            return "unsold"
    if not _room(b, cfg, skill, notes):
        return "full"
    if used_up(b):
        b.log(_("Vitality is used up for today - not setting out"), speak=True)
        return "vitality"
    v = vitality_kept(b, cfg, force=True)
    if v is not None:
        b.log(_("Vitality is down to {n}, where you set gathering outside to stop", n=v), speak=True)
        return "kept"
    if end_at is not None and b.clock.time() >= end_at:
        return "time"
    return ""


def _outside(b: Bot, cfg: dict[str, Any], skill: str, rank: int | None, level: int | None,
             end_at: float | None, notes: list[str]) -> str:
    """Gather at the outside places, one after another as they refuse us. Why it ended."""
    left = 0
    why = ""
    unreachable: set[str] = set()         # places the way to failed this run (the named one: twice)
    way_failed: dict[str, int] = {}       # failed ways per place; the place the player named gets a second try
    said_missing = False
    refused: set[str] = set()             # places the game refused this run: a place the player named or added is
                                          # tried again in the next run, never again in this one
    while True:
        b.check()
        if end_at is not None and b.clock.time() >= end_at:
            return "time"
        out = unreachable | refused
        every = places(cfg, skill)
        # (a named place the game refused is no longer in the list given to choose(), which then takes the best
        # automatic place; one the way to failed stops the run below)
        p = choose([q for q in every if place_key(q) not in out], level, rank, cfg, trip_cost(b))
        stuck = _chosen_place_unreachable(every, cfg, unreachable, refused)
        said_missing = _say_absent(b, cfg, every, p, said_missing)
        if p is None or stuck:
            msg = (_("couldn't get to the place you chose - not gathering anywhere else")
                   if stuck else
                   _("no outside place was chosen: the character level couldn't be read - try again")
                   if level_missing(every, level) else
                   _("the game let us gather at none of the outside places we tried - none left to try")
                   if refused else
                   _("no outside place to gather at for this character - stand on one and add it in "
                     "Tools, Gathering"))
            b.log(msg, speak=True)
            notes.append(msg)
            return why
        ready = _ready(b, cfg, skill, notes, end_at)
        if ready:
            return ready
        went = _go_to(b, p)
        if went == "unreachable":
            _way_failed(cfg, p, way_failed, unreachable)
        if went:
            continue
        try:
            why = _gather_at_destination(b, cfg, skill, p, end_at, notes)
        except Respawned:
            why = "left"
        if why == "refused":
            b.log(_("the game doesn't let us gather at {place} - trying another place", place=p["label"]), speak=True)
            refuse(b, cfg, p, rank)
            refused.add(place_key(p))
            continue
        if why == "unstarted":
            # our own miss, not the place's: no other place would fare better, and nothing is noted against it
            msg = _("couldn't start {skill} from the bag's Profession skills panel", skill=_(skill))
            b.log(msg, speak=True)
            notes.append(msg)
            return why
        if why in ("left", "lost"):
            left += 1
            if left >= LEFT_MOST:
                notes.append(_("moved off {place} too often", place=p["label"]))
                return why
            continue
        if why in ("repair", "full"):
            if _put_right(b, cfg, skill, p, why):
                continue                      # (the next turn walks back to the place)
            notes.append(_("the bag is full"))
        return why


def _put_right(b: Bot, cfg: dict[str, Any], skill: str, p: dict[str, Any], why: str) -> bool:
    """A trip that lets gathering go on: to the blacksmith, or off with a full bag. False for a bag
    that stays full."""
    if why == "repair":
        try:
            smith.trip(b)
        except Respawned:
            pass                        # died on the way: back to the place, the trip still wanted
        return True
    if not (disposes(cfg) and cfg.get("when_full", "sell") == "sell"):
        return False
    b.log(_("the bag is full - off to the storehouse, then back to {place}", place=p["label"])
          if cfg.get("store") else _("the bag is full - off to sell, then back to {place}", place=p["label"]))
    return _sell(b, cfg, skill) > 0


def _way_failed(cfg: dict[str, Any], p: dict[str, Any], way_failed: dict[str, int], unreachable: set[str]) -> None:
    """The way to a place failed: it is given up at once, the place the player named after WAY_TRIES."""
    key = place_key(p)
    way_failed[key] = way_failed.get(key, 0) + 1
    want = (cfg.get("place") or "").strip().lower()
    if way_failed[key] >= (WAY_TRIES if want and p["label"].lower() == want else 1):
        unreachable.add(key)


def _say_absent(b: Bot, cfg: dict[str, Any], every: list[dict[str, Any]], p: dict[str, Any] | None,
                said: bool) -> bool:
    """The player named a place the list has none by that name of any more, and another is used: said
    once. Whether it has been said."""
    want = (cfg.get("place") or "").strip().lower()
    if said or p is None or not want or any(q["label"].lower() == want for q in every):
        return said
    b.log(_("the place you chose isn't in the list - gathering at {place} instead", place=p["label"]), speak=True)
    return True


def _chosen_place_unreachable(every: list[dict[str, Any]], cfg: dict[str, Any], unreachable: set[str],
                              refused: set[str]) -> bool:
    """The place the player named can't be walked to: none of it is left to try and the way to it failed.
    (One the game refused is another matter: it isn't kept for a place that can't be gathered at.)"""
    want = (cfg.get("place") or "").strip().lower()
    named = {place_key(q) for q in every if want and q["label"].lower() == want}
    return bool(named) and named <= unreachable | refused and bool(named & unreachable)


def _gather_at_destination(b: Bot, cfg: dict[str, Any], skill: str, place: dict[str, Any],
                          end_at: float | None, notes: list[str]) -> str:
    """Start after travel if there is time left and report gathering only after a cast."""
    if end_at is not None and b.clock.time() >= end_at:
        return "time"
    before_casts = getattr(b, "gather_casts", 0)
    beasts.off(b)
    try:
        return gather_here(b, cfg, skill, place, end_at)
    finally:
        # however the visit ended (a full bag, a move off the spot, a death too): it gathered if it cast
        note = _("gathered at {place}", place=place["label"])
        if getattr(b, "gather_casts", 0) > before_casts and note not in notes:
            notes.append(note)


def _go_to(b: Bot, p: dict[str, Any]) -> str:
    """The way to an outside place: "" there, "respawned" (died on the way: choose again) or
    "unreachable" (the way failed, said)."""
    try:
        b.travel(int(p["map"]), (int(p["x"]), int(p["y"])))
    except Respawned:
        return "respawned"
    except Stopped as e:
        if b.stop_event.is_set() or getattr(e, "final", False):
            raise
        b.log(_("couldn't get to {place}: {why}", place=p["label"], why=e), speak=True)
        return "unreachable"
    return ""
