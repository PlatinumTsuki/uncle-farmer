"""Bosses: the named field bosses, which the bot keeps away from.


The game describes every monster as "<name>; level <n> <ordinary | elite | super> monster; ...".
Not every super monster is a field boss: most are dungeon bosses and event monsters. The field
bosses (Pig-Face Bat King, Man-wolf Caesar, Monkey King, Lich King...) are the super monsters the
game lists twice, a Demonized and a plain version, one per level band; data/bosses.json holds
them, by hand. Check its names against the game's text with

    python -m unclefarmer.engine.bosses

The game files say nothing about when a boss appears, so the bot goes by what it sees: a boss in
sight is never a target, nor is anything close to it, the patrol keeps clear of it, and the bot
walks off when one comes within boss_distance steps (0: off), some classes raising their own skills
on the way (engine/bossflight). A boss that keeps coming back
(boss_walk_offs walk-offs in five minutes, 3 unless the player chose otherwise, or nowhere further
off to go) is left behind for a while, unless boss_leave is off: out through a door far from it (the
walk there going round it, as a walk-off does), a wait on the other side (boss_away_first seconds,
doubled each time it is still there on the way back, up to boss_away_most), and back to farming - at
once when the game says the boss is dead.
With boss_away_farm the bot fights what it meets on the way to the door and farms the map it waits on
- near where it came onto it for a short wait, further for a longer one, most maps whole for a wait of
20 minutes (FarmingMixin.away_leash), the way back always short next to the wait - a field or a road
whose monsters are no stronger than those of the farm: none with more HP than the farm's (by half
again), and not the map at all when the map data says its monsters are stronger. A wait used to be
a long stand by the door, doing nothing but fighting back.

A boss's death is said to the whole server, on the game's news channel, in the boss's own last words:
"Whale Monster Bigger: Damn <player> doesn't even let go of rare and protected animals!", "Pig-Face
Bat King: <player>, sooner or later your blood will be my luscious drink!". data/bosses.json holds
each field boss's line, from the game's language files ("deaths"): the one who speaks isn't always
the boss we see (Doctor's Super Robot's words are Doctor Meow Meow's, Vampire Lord Dracula's Blood
Lord Dracula's), and Death Worm's and Barbarian Tyrant's are a story told ("A loud noise has echoed
from the undergrounds of Takama Desert..."). The demonized bosses are the Demon World's, a raid the
game says nothing of. The line names no map, so it is taken for the boss we left by its name alone;
one of the same name dead elsewhere only brings us back early, where the boss still there is left
again as before.

With boss_notice_rooms, each boss that comes into sight is told to the chat rooms the player ticked
(team, gang, international, global), in English: its name, the map and where (announce) - or in the
player's own words (boss_notice_text, with %boss%, %map% and %pos%).

With skip_demonized_elites, a demonized elite is kept away from the same way, closer in: no target
within ELITE_CLEAR steps of one, the patrol keeps clear of it, and a walk-off when it comes within
ELITE_KEEP steps - but never a trip off the map, and one that attacks us is fought.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Callable, Container, Sequence
from typing import Any, TYPE_CHECKING, cast

from .. import applog, atlas, chat, jsonio, paths, settings
from ..atlaslib import cell_on
from . import fieldnotes, hazards, keepoff, poisonmap
from ..i18n import _
from ..link import AgentError
from .botparts.base import LosingFight, Respawned, snap_map

if TYPE_CHECKING:
    from ..atlaslib import Cell, MapModel
    from .bossflight import Flight
    from .bot import Bot

DESCRIPTION = re.compile(r"^([^;]{2,60}); level (\d+) super monster;")
# ... the same in the game's own files, where the level may be a placeholder or nothing
SUPER = re.compile(r"^([^;]{2,60});\s*level\b[^;]*\bsuper monster\b", re.I)
FILE = os.path.join(paths.DATA, "bosses.json")
_super: tuple[str, frozenset[str]] | None = None   # (the game folder read, the names its text calls super)
_names: dict[str, int] | None = None
_others: frozenset[str] | None = None
_deaths: tuple[dict[str, re.Pattern[str]], list[str]] | None = None   # (death lines, what is wrong with them)

ELITE_KEEP = 30        # steps: a demonized elite closer than this is walked away from (skip_demonized_elites)
ELITE_CLEAR = 40       # steps: no target and no patrol cell this close to one
SEEN_FOR = 60.0        # seconds a boss or elite gone out of sight is still kept clear of by the patrol
FLEES_TO_LEAVE = 3     # walk-offs from bosses within FLEE_WINDOW before the map is left (boss_walk_offs)
FLEE_WINDOW = 300.0
AWAY_FIRST = 60.0      # seconds waited on the other side of the door the first time (boss_away_first)...
AWAY_MOST = 300.0      # ...doubled each time the boss is still there, up to this (boss_away_most)
AWAY_RESET = 900.0     # back from a wait longer ago than this: the next wait starts over
LEAVE_KINDS = ("field", "transit", "town")   # maps a door may take us to for the wait
FARM_KINDS = ("field", "transit")            # ...and those of them the wait may farm
DOOR_DETOUR = 60.0     # steps further a door to a map we may farm may be than the nearest door
DEATH_CHANNEL = 34     # the game's news channel, which says a boss's death (death_news)
NEWS_EVERY = 3.0       # seconds between looks at the news during a wait away
DEATH_SHOWS = 5.0      # seconds a boss the game said is dead may still look alive in front of us
STUCK_FOR = 30.0       # seconds no fight or walk is broken off for a boss after keep_away found nothing to do
GOOD_GAIN = 8.0        # keep_away: a spot this much further from the threats, with a way round them, will do
LEAST_GAIN = 3.0       # ...and one this much further is still taken before a way that runs past them
BOSS_DEATH_WINDOW = 120.0   # a boss's hit on us this long before we were back from a death: it killed us
BOSS_LAST_HIT = 15.0   # seconds between a boss's last hit and the last hit of all for that boss to be the killer
BOXED_SEEN = 15.0      # seconds a boss gone from sight still boxes the patrol in (boxed_in)
BOXED_REACH = 40.0     # ... when within boss_distance and this (the patrol's random reach) of us


def _from_texts(path: str) -> dict[str, int]:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    out: dict[str, int] = {}

    def walk(x: object) -> None:
        if isinstance(x, str):
            m = DESCRIPTION.match(x)
            if m:
                out.setdefault(" ".join(m.group(1).split()).lower(), int(m.group(2)))
        elif jsonio.is_object(x):
            for v in x.values():
                walk(v)
        elif jsonio.is_array(x):
            for v in x:
                walk(v)
    walk(data.get("texts", data))
    return out


def names() -> dict[str, int]:
    """{boss name in lower case: level}."""
    global _names
    if _names is None:
        got: dict[str, int] = {}
        try:
            table: object = jsonio.read(FILE).get("bosses", {})        # (a byte order mark is no fault)
        except (OSError, ValueError, AttributeError):
            table = None
        if jsonio.is_object(table):
            got = {_key(name): level for name, level in table.items() if _key(name)}   # (as written by hand)
        _names = got
    return _names


def others() -> frozenset[str]:
    """The names (lower case) of the game's super monsters that aren't field bosses: dungeon and
    event bosses (data/bosses.json "others"). They only tell a boss in a dungeon (is_dungeon_boss)."""
    global _others
    if _others is None:
        try:
            found: object = jsonio.read(FILE).get("others")
        except (OSError, ValueError, AttributeError):
            found = None
        rows: list[object] = list(found) if jsonio.is_array(found) else []
        _others = frozenset(_key(name) for name in rows if isinstance(name, str) and _key(name))
    return _others


def is_dungeon_boss(e: dict[str, Any]) -> bool:
    """A boss met in a dungeon: any super monster of the game's, a field boss's name too."""
    return e.get("kind") == "monster" and (_listed(e, others()) or is_boss(e))


def _key(name: object) -> str:
    """A boss's name as data/bosses.json holds it: lower case, single spaces."""
    return " ".join(str(name or "").split()).lower()


def _listed(e: dict[str, Any], table: Container[str]) -> bool:
    """A being's name is in table: as shown, or as the server sent it (a language pack may reword it)."""
    return _key(e.get("name")) in table or _key(e.get("server_name")) in table


_TOKEN = re.compile(r"\w+|[^\w\s]")      # a word, or one sign
_QUOTES = "'’‘`"               # the apostrophe, as a text may give it
DEATH_WORDS = 3                           # a death line has at least this many words of its own


def death_line(line: str) -> re.Pattern[str] | None:
    """A death line of data/bosses.json as a pattern: the game's words and signs in that order, in
    any case and with any spacing between them (a space more after "...", none before ":"), an
    apostrophe of any kind; its {c} (the player who killed the boss) any name, its {s} anything at
    all. None for a line with fewer than DEATH_WORDS words of its own: one that is only {c} would
    take any news for the boss's death."""
    out: list[str] = []
    words = 0
    for part in re.split(r"(\{[cs]\})", line):
        if part == "{c}":
            out.append(r"\S(?:.*?\S)?")       # a name: never empty, never only spaces
        elif part == "{s}":
            out.append(r".*?")
        else:
            for token in _TOKEN.findall(part):
                words += token[0].isalnum() or token[0] == "_"
                out.append("[%s]" % _QUOTES if token in _QUOTES else re.escape(token))
    if words < DEATH_WORDS:
        return None
    return re.compile(r"\s*".join(out), re.I)


def _death_table() -> tuple[dict[str, re.Pattern[str]], list[str]]:
    """(the death lines by boss, what is wrong with the table: a line that can't be one, a boss
    given two), read once."""
    global _deaths
    if _deaths is None:
        got: dict[str, re.Pattern[str]] = {}
        faults: list[str] = []
        try:
            table: object = jsonio.read(FILE).get("deaths")
        except (OSError, ValueError, AttributeError):
            table = None
        if jsonio.is_object(table):
            for name, line in table.items():
                key = _key(name)
                p = death_line(line) if isinstance(line, str) else None
                if not key or p is None:
                    faults.append("not a death line: %s" % (name or "(no name)"))
                elif key in got:
                    faults.append("given twice: %s" % key)    # the first one is kept
                else:
                    got[key] = p
        _deaths = (got, faults)
    return _deaths


def deaths() -> dict[str, re.Pattern[str]]:
    """{boss name in lower case: its death line}: the last words the game says to the whole server
    when the boss is killed (data/bosses.json "deaths", from the game's language files). The one who
    speaks isn't always the boss we see (Doctor's Super Robot's is Doctor Meow Meow's), and two are
    a story told instead (Death Worm, Barbarian Tyrant). A line that can't be one is left out."""
    return _death_table()[0]


def is_boss(e: dict[str, Any]) -> bool:
    return e.get("kind") == "monster" and _listed(e, names())


def super_monsters() -> frozenset[str]:
    """The names (lower case) the game's own text calls "super monster" (its list of beings,
    language/english/more/role_description_npc.txt in the player's game folder): the field bosses,
    and the bosses of the dungeons and the events. Both lines of an entry count, the server's name and
    the language pack's. Empty while the file can't be read: no such monster is known then."""
    global _super
    folder = str(settings.load_app().get("game_folder") or "")
    if _super is not None and _super[0] == folder:
        return _super[1]
    found: set[str] = set()
    if folder:
        try:
            with open(os.path.join(folder, "language", "english", "more", "role_description_npc.txt"),
                      encoding="utf-8-sig", errors="replace") as f:
                found = {_key(m.group(1)) for line in f if (m := SUPER.match(line.strip()))}
        except OSError:
            return frozenset()          # (not kept: read again at the next ask)
    _super = (folder, frozenset(found))
    return _super[1]


def is_super(e: dict[str, Any]) -> bool:
    """A monster the game calls "super": in a dungeon, that is its boss (the field bosses, which the
    bot keeps away from, are is_boss's)."""
    return e.get("kind") == "monster" and _listed(e, super_monsters())


def is_demonized_elite(e: dict[str, Any]) -> bool:
    """A "demonized" monster that isn't one of the field bosses: the game's demonized elites
    (demonized Boar, black bear, Water Elf...), much stronger than the monsters around them. Some
    players leave them alone (skip_demonized_elites): one the same level as the character can kill
    it, depending on its gear."""
    name = " ".join((e.get("name") or "").split()).lower()
    return e.get("kind") == "monster" and name.startswith("demonized ") and name not in names()


def in_sight(snap: dict[str, Any]) -> list[dict[str, Any]]:
    """The living bosses in sight."""
    return [e for e in snap.get("entities", ()) if e.get("hp", 0) > 0 and is_boss(e)]


def too_close(e: dict[str, Any], bosses: list[dict[str, Any]], keep: float) -> bool:
    """Within keep steps of any of these bosses (straight line)."""
    return any(math.hypot(e["x"] - b["x"], e["y"] - b["y"]) < keep for b in bosses)


def elites_in_sight(bot: Bot, snap: dict[str, Any]) -> list[dict[str, Any]]:
    """The living demonized elites in sight, when the profile leaves them alone (else none)."""
    if not bot.p.get("skip_demonized_elites"):
        return []
    return [e for e in snap.get("entities", ()) if e.get("hp", 0) > 0 and is_demonized_elite(e)]


def no_go(bot: Bot, snap: dict[str, Any]) -> list[tuple[float, float, float]]:
    """Circles (x, y, radius) the patrol keeps out of on this map: every boss (boss_distance) and,
    when elites are left alone, every demonized elite (ELITE_CLEAR), in sight or seen within the
    last SEEN_FOR seconds - one that walked out of sight is most likely still there."""
    now = bot.clock.time()
    mid = snap_map(snap)
    seen = _seen(bot)
    keep = bot.p.get("boss_distance", 40)
    for b in in_sight(snap) if keep else []:
        seen[b["id"]] = (mid, b["x"], b["y"], float(keep), now, str(b.get("name") or ""), True)
    for e in elites_in_sight(bot, snap):
        seen[e["id"]] = (mid, e["x"], e["y"], float(ELITE_CLEAR), now, str(e.get("name") or ""), False)
    for k in [k for k, v in seen.items() if now - v[4] > SEEN_FOR or v[0] != mid]:
        del seen[k]
    return [(v[1], v[2], v[3]) for v in seen.values()]


Seen = tuple[Any, float, float, float, float, str, bool]     # (map, x, y, steps kept, when, name, a boss)


def _seen(bot: Bot) -> dict[int, Seen]:
    """The bosses and elites seen lately (no_go keeps it): by id."""
    seen: dict[int, Seen] = bot.__dict__.setdefault("dangers_seen", {})
    return seen


def note(bot: Bot, act: str, boss: dict[str, Any], dist: float | None, map_id: int | None = None) -> None:
    """A decision about a boss to the field log (kind "boss"): what was done - "walk-off", "leave",
    "stuck" (nowhere further off, no way out), "fight", "walk" (a fight or a patrol walk broken
    off), "boxed in" (no patrol cell clear of it), "death wait", "hide" and "jump" (the class's
    skills on a walk-off, bossflight) - and how far it stood. Before these, a player's week of
    deaths by a boss could not say where the boss had been."""
    applog.field({"kind": "boss", "who": getattr(bot, "character", None),
                  "map": map_id if map_id is not None else getattr(bot, "farming_on", None),
                  "name": boss.get("name"), "dist": None if dist is None else round(dist, 1), "act": act})


def nearest(snap: dict[str, Any]) -> tuple[dict[str, Any], float] | None:
    """The nearest boss in sight and how far it is, or None."""
    me = snap["self"]
    found = [(b, math.hypot(b["x"] - me["x"], b["y"] - me["y"])) for b in in_sight(snap)]
    return min(found, key=lambda t: t[1], default=None)


def coming(bot: Bot, snap: dict[str, Any]) -> tuple[dict[str, Any], float] | None:
    """A boss within boss_distance of us while farming a public map: a fight or a patrol walk under
    way stops for it, and the farm loop walks off (keep_away). It was looked for between fights
    only: a boss came up during a fight or a walk, and a Hunter died to one hit and another on
    the same map six times in a night. None when boss_distance is 0, in a dungeon, not farming,
    travelling, on another map than the farm's (a wait away from a boss, a trip to town: no
    keep_away follows there; a chest hunt's walk is on the farm map, so it counts), or for STUCK_FOR
    after keep_away found nothing to do (no spot further
    off, no way out)."""
    farm = getattr(bot, "farming_on", None)
    if farm is None or getattr(bot, "in_instance", False):
        return None
    if getattr(bot, "traveling", False) and not getattr(bot, "chest_hunting", False):
        return None                   # (a chest hunt walks as a trip, but on the farm map)
    if snap_map(snap) != farm:
        return None
    keep = bot.p.get("boss_distance", 40)
    if not keep or bot.clock.time() < bot.__dict__.get("boss_stuck_until", 0.0):
        return None
    got = nearest(snap)
    return got if got is not None and got[1] < keep else None


def clear_of(c: Sequence[float], circles: Sequence[tuple[float, float, float]]) -> bool:
    """Outside every one of these circles."""
    return all(math.hypot(c[0] - x, c[1] - y) >= r for x, y, r in circles)


def player_no_go(bot: object) -> list[tuple[float, float, float]]:
    """The farming spot's own no-go circles (x, y, radius), drawn by the player: never walked into,
    whatever the walk is for - the patrol kept out of them, but the no-kill watchdog, walking off
    from a boss, the chest hunt and the walks to a chest or a corpse went straight through."""
    return list(getattr(bot, "spot_no_go", ()) or ())


def keep_away(bot: Bot, snap: dict[str, Any], map_id: int, area: Sequence[float] | None,
              done: Callable[[], bool] | None = None, leave: bool = True) -> bool:
    """A boss within boss_distance of us, or a demonized elite within ELITE_KEEP (skip_demonized_elites,
    and not one attacking us): walk to the reachable spot furthest from them (the farm area first),
    by a way that goes round them, not past them (keepoff).
    A boss we keep walking off from - boss_walk_offs times within FLEE_WINDOW, or with nowhere
    further off to go - is left behind for a while instead (leave_for_a_while), unless boss_leave
    is off: then it is farmed on, away from it, as an elite is. done: the farm's own end (its
    minutes, kills, until), which ends a wait away too. leave=False: a walk-off only, never a trip
    off the map nor a walk-off counted (the wait away, which is a trip already). True when we
    moved, so the farm loop looks again."""
    me = snap["self"]
    near = _near(bot, snap, me)
    if not near:
        return False
    def dist(t: tuple[dict[str, Any], float]) -> float:
        return math.hypot(t[0]["x"] - me["x"], t[0]["y"] - me["y"])
    _tell(bot, *min(near, key=dist), int(dist(min(near, key=dist))))
    boss = min((t for t in near if is_boss(t[0])), key=dist, default=None)
    leaves = leave and bool(bot.p.get("boss_leave", True))
    now = bot.clock.time()
    flees: list[float] = [t for t in bot.__dict__.get("boss_flees", []) if now - t <= FLEE_WINDOW]
    bot.__dict__["boss_flees"] = flees
    if boss and leaves and len(flees) >= walk_offs(bot.p) and leave_for_a_while(bot, map_id, *boss, done=done):
        return True
    keep = max(k for _e, k in near)
    best = _furthest(bot, map_id, area, me, [t[0] for t in _near(bot, snap, me, everyone=True)], keep)
    if best is None:
        # nowhere further off within reach: leave a boss behind; an elite is farmed on, away from it
        if bool(boss) and leaves and leave_for_a_while(bot, map_id, *boss, done=done):
            return True
        if boss:
            # nothing done: no fight or walk is broken off for it a while (coming), or the farm
            # would stop each fight for it, come back here, and do nothing again
            bot.__dict__["boss_stuck_until"] = now + STUCK_FOR
            note(bot, "stuck", boss[0], dist(boss), map_id)
        return False
    if boss and leave:
        flees.append(now)
        note(bot, "walk-off", boss[0], dist(boss), map_id)
    _walk_off(bot, map_id, area, best, boss[0] if boss else None)
    return True


def _walk_off(bot: Bot, map_id: int, area: Sequence[float] | None, best: tuple[int, int],
              boss: dict[str, Any] | None) -> None:
    """The walk to the spot away, the class raising its own skills on the way from a boss
    (bossflight): after its hide or jump, on again while a boss or elite is still close (the same
    walk-off)."""
    from . import bossflight
    flight = bossflight.start(bot, boss) if boss is not None else None

    def far_enough(_me: dict[str, Any]) -> bool:
        if flight is not None and flight.short_of_hide:
            return False          # (on past the boss's reach for the hide, with a short boss_distance)
        s = bot.snap()
        return not _near(bot, s, s["self"])
    near = flight.near(far_enough) if flight is not None else far_enough
    with bot.timed("search"), keepoff.around(bot, _way_round(bot)), bossflight.walking(bot, flight):
        bot.walk_to(best, near=near)
        for _stop in range(bossflight.STOPS):
            if flight is None or not flight.act():
                return
            s = bot.snap()
            close = _near(bot, s, s["self"])
            if not close:
                return
            threats = [t[0] for t in _near(bot, s, s["self"], everyone=True)]
            again = _furthest(bot, map_id, area, s["self"], threats, max(k for _e, k in close))
            if again is None:
                return
            bot.walk_to(again, near=near)


def _tell(bot: Bot, e: dict[str, Any], keep: float, n: int) -> None:
    """Say once for each boss that it is close and kept away from; an elite only goes in the log
    (they are common, and speech reaches every window)."""
    told = bot.__dict__.setdefault("bosses_told", set())
    if e["id"] in told:
        return
    told.add(e["id"])
    if is_boss(e):
        bot.log(_("{boss} (a boss) is {n} steps away - keeping {keep} steps from it",
                  boss=e["name"], n=n, keep=int(keep)), speak=True)
    else:
        bot.log(_("{elite} (a demonized elite) is {n} steps away - keeping {keep} steps from it",
                  elite=e["name"], n=n, keep=int(keep)))


# Telling other players of a boss seen (boss_notice_rooms): the chat channels it may go to, in the
# order the character window shows them - the team, the gang, the international room, the whole
# server. Never the map's channel: whoever is on the map sees the boss for themselves.
NOTICE_ROOMS = (4, 3, 5, 0)
NOTICE_EVERY = 600.0   # seconds: one notice a map at most this often (a boss that comes and goes)
NOTICE_AGAIN = 1800.0  # seconds without seeing a boss before it is told as a new one


def notice_rooms(p: dict[str, Any]) -> list[int]:
    """The chat channels the player ticked for boss notices, in NOTICE_ROOMS' order."""
    chosen: object = p.get("boss_notice_rooms") or []
    items: list[object] = list(cast("list[object]", chosen)) if isinstance(chosen, (list, tuple)) else []
    picked = set(items)
    return [c for c in NOTICE_ROOMS if c in picked]


_FIELD = re.compile(r"%(boss|map|pos)%", re.I)     # what a player's own notice may name


def notice_text(boss: dict[str, Any], map_id: int, own: str = "") -> str:
    """The notice. Without the player's own line (boss_notice_text), in English whatever the bot's
    language: the rooms hold players of every language, and the game's boss and map names are
    English anyway. The player's own line is theirs, with %boss%, %map% and %pos% (any case) put in
    for the boss's name, the map's name and where it stands ("105, 100"), on one line."""
    where = str(atlas.maps().get(int(map_id), {}).get("name") or map_id).strip()
    pos = "%d, %d" % (int(boss["x"]), int(boss["y"]))
    line = " ".join(str(own or "").split())
    if not line:
        return "%s (a boss) on %s at %s" % (boss["name"], where, pos)
    fields = {"boss": str(boss["name"]), "map": where, "pos": pos}
    return _FIELD.sub(lambda m: fields[m.group(1).lower()], line)


def gangless(bot: Bot, snap: dict[str, Any]) -> bool:
    """The character is in no gang: the game keeps the gang's id in our own side, and its gang
    attack mode wants it positive (as crafting.is_gangless reads it)."""
    side = snap["self"].get("side")
    return isinstance(side, int) and side <= 0


def refused_why(answer: str) -> str:
    """Why the agent didn't send a line, for the player (as chat.ChatSender.say says it)."""
    if "international" in answer:
        return _("Join an international room in the game first.")
    return _("The game didn't take it: {why}", why=answer)


def announce(bot: Bot, snap: dict[str, Any], map_id: int) -> None:
    """Tell the ticked chat rooms of each boss that comes into sight: once a boss on a map, and once
    a map every NOTICE_EVERY at most (a second boss within that time isn't told). A boss that comes
    back takes the id of the one before it: the game having said that one dead meanwhile, or
    NOTICE_AGAIN without seeing it, makes it another. The game takes any line for the team or the
    gang - one with no team goes nowhere, unsaid -; a character in no gang isn't sent one, and a
    refused international line is said in the log. The farm goes on."""
    rooms = notice_rooms(bot.p)
    if not rooms:
        return
    told: dict[tuple[int, int], Sighting] = bot.__dict__.setdefault("boss_noticed", {})
    last: dict[int, float] = bot.__dict__.setdefault("boss_noticed_at", {})
    now = bot.clock.time()
    for key, was in list(told.items()):        # (also what keeps their deaths listened for)
        if now - was.seen > NOTICE_AGAIN or (now - was.seen > DEATH_SHOWS and was.dead()):
            del told[key]
    for boss in in_sight(snap):
        key = (int(map_id), boss["id"])        # (the game's monster ids are only the map's)
        if key in told:
            told[key].again()
            continue
        told[key] = Sighting(bot, str(boss.get("name") or ""))
        if now - last.get(int(map_id), -NOTICE_EVERY) < NOTICE_EVERY:
            continue
        last[int(map_id)] = now
        _tell_rooms(bot, snap, boss, notice_text(boss, map_id, str(bot.p.get("boss_notice_text") or "")), rooms)


def _tell_rooms(bot: Bot, snap: dict[str, Any], boss: dict[str, Any], text: str, rooms: list[int]) -> None:
    sent: list[str] = []
    for room in rooms:
        name = _(chat.CHANNELS[room])
        if room == 3 and gangless(bot, snap):
            bot.log(_("not telling {room} of {boss}: the character is in no gang", room=name, boss=boss["name"]))
            continue
        try:
            answer = bot.a.send("say %d %s" % (room, text))
        except (AgentError, OSError) as e:
            answer = str(e)
        if answer == "sent":
            sent.append(name)
        else:
            bot.log(_("couldn't tell {room} of {boss}: {why}", room=name, boss=boss["name"], why=refused_why(answer)))
    if sent:
        bot.log(_("told {rooms}: {line}", rooms=", ".join(sent), line=text))


def _near(bot: Bot, snap: dict[str, Any], me: dict[str, Any], everyone: bool = False) -> list[tuple[dict[str, Any], float]]:
    """(boss or elite, steps kept from it) for those closer than that - every one in sight with
    everyone. Elites only with skip_demonized_elites, and never one attacking us: that one is fought."""
    keep = bot.p.get("boss_distance", 40)
    out: list[tuple[dict[str, Any], float]] = [(b, keep) for b in in_sight(snap)] if keep else []
    elites = elites_in_sight(bot, snap)
    if elites:
        hitting = bot.attackers()
        out += [(e, ELITE_KEEP) for e in elites if e["id"] not in hitting]
    if everyone:
        return out
    return [(e, k) for e, k in out if math.hypot(e["x"] - me["x"], e["y"] - me["y"]) < k]


def threatened(bot: Bot, snap: dict[str, Any]) -> bool:
    """Is a boss (or a demonized elite kept away from) closer to us than the steps kept from it?"""
    return bool(_near(bot, snap, snap["self"]))


def _threats(bot: Bot, snap: dict[str, Any]) -> list[keepoff.Threat]:
    """(x, y, steps kept) of every boss and elite in sight that is kept away from."""
    return [(e["x"], e["y"], float(k)) for e, k in _near(bot, snap, snap["self"], everyone=True)]


def _way_round(bot: Bot, left: tuple[int, dict[str, Any], float] | None = None) -> keepoff.Planner:
    """The walk away from them is planned round them (keepoff), where they stand when it is planned -
    and planned again after a hit, a pause or someone in the way. left: (map, boss, steps kept) of the
    boss its map is left for, kept round where it was last seen while it is out of sight (the patrol it
    boxed in)."""
    def plan(m: MapModel, here: Cell, goal: Cell) -> MapModel:
        snap = bot.snap()
        threats = _threats(bot, snap)
        if left is not None and snap_map(snap) == left[0]:
            _mid, boss, keep = left
            if all(_key(b.get("name")) != _key(boss.get("name")) for b in in_sight(snap)):
                threats.append((float(boss["x"]), float(boss["y"]), keep))
        for ring in keepoff.rings(m, here, threats):
            if keepoff.reached(ring, ring.steps_arr(here), goal):
                return ring
        return m
    return plan


def _furthest(bot: Bot, map_id: int, area: Sequence[float] | None, me: dict[str, Any],
              threats: list[dict[str, Any]], keep: float) -> tuple[int, int] | None:
    """The cell, of a few drawn at random, furthest from every threat that we can walk to round them
    (keepoff.rings), on our side of the nearest one before any past it: the widest way round that takes
    us well away (out of the kept steps, or GOOD_GAIN further), else any way round that takes us
    LEAST_GAIN further; with no way round at all, the furthest of them by whatever way there is. None
    when none is further from them than where we stand."""
    round_them = [(t["x"], t["y"], float(keep)) for t in threats]
    def spacing(c: Sequence[float]) -> float:
        return min(math.hypot(c[0] - x["x"], c[1] - x["y"]) for x in threats)
    radius = int(keep) + 20
    mine = player_no_go(bot)
    cells = [c for c in (bot.random_cell(map_id, area, me, radius=radius, clear_of=mine) for _i in range(24)) if c]
    if area:
        cells += [c for c in (bot.random_cell(map_id, None, me, radius=radius, clear_of=mine) for _i in range(16)) if c]
    if not cells:
        return None
    stand = spacing((me["x"], me["y"]))
    m = hazards.ground(bot, map_id)
    here = keepoff.here_cell(m, me)
    closest = min(round_them, key=lambda t: math.hypot(t[0] - here[0], t[1] - here[1]))
    def ours(c: Sequence[float]) -> bool:
        return keepoff.near_side(c, closest, here)
    little: tuple[int, int] | None = None
    for ring in keepoff.rings(m, here, round_them):
        field = ring.steps_arr(here)
        found = [c for c in cells if keepoff.reached(ring, field, c)]
        for group in ([c for c in found if ours(c)], found):
            if not group:
                continue
            best = max(group, key=spacing)
            if spacing(best) >= min(keep, stand + GOOD_GAIN):
                return best
            if spacing(best) >= stand + LEAST_GAIN and (
                    little is None or (ours(best), spacing(best)) > (ours(little), spacing(little))):
                little = best
    if little is not None:
        return little
    best = max(cells, key=spacing)
    return best if spacing(best) > stand else None


def walk_offs(p: dict[str, Any]) -> int:
    """How many walk-offs from a boss within FLEE_WINDOW before its map is left (0: at once)."""
    n = p.get("boss_walk_offs", FLEES_TO_LEAVE)
    return max(0, int(n)) if isinstance(n, (int, float)) and not isinstance(n, bool) else FLEES_TO_LEAVE


def away_times(p: dict[str, Any]) -> tuple[float, float]:
    """(seconds away the first time, the most it doubles up to): the player's, the most never under
    the first."""
    def seconds(key: str, default: float) -> float:
        v = p.get(key, default)
        return max(1.0, float(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else default
    first = seconds("boss_away_first", AWAY_FIRST)
    return first, max(first, seconds("boss_away_most", AWAY_MOST))


def _top_level(mid: int) -> int:
    """The strongest monster level of the map's spawns, 0 when the map data has none."""
    spawn: dict[str, Any] = atlas.maps().get(int(mid), {}).get("spawn") or {}
    found: list[object] = list(spawn.get("levels") or [])
    levels = [v for v in found if isinstance(v, int)]
    return max(levels, default=0)


def may_farm(bot: Bot, dest: int, home: int) -> bool:
    """May a wait away from a boss farm map dest? A field or a road (never a town or a dungeon) -
    unless the map data gives its monsters' levels and they are stronger than both the farm's own
    (home) and the character's level + atlas.LEVEL_ABOVE (the game's full-loot band): the map next
    door can be a much harder one, and the wait is no place to die. The data has levels for few
    maps, so the wait itself also leaves alone what has more HP than the monsters farmed at home
    (FarmingMixin.farm_away, AWAY_HP)."""
    if atlas.kind(dest) not in FARM_KINDS:
        return False
    top = _top_level(dest)
    if not top:
        return True
    from .repair import level
    lv = level(bot)
    return top <= max(_top_level(home), lv + atlas.LEVEL_ABOVE if lv > 0 else 0)


def way_out(map_id: int, me: dict[str, Any], boss: dict[str, Any], keep: float,
            prefer: Callable[[int], bool] | None = None, *,
            allowed: Callable[[int], bool] | None = None) -> dict[str, Any] | None:
    """The nearest door we can walk to that is at least keep steps from the boss and leads to an
    ordinary map (a field, a road or a town: never a dungeon or a closed map), and that allowed(map)
    accepts. prefer(map): a door to such a map is taken instead when it is at most DOOR_DETOUR steps
    further (a map the wait can farm)."""
    m = atlas.model(map_id)
    mx, my = cell_on(m, me["x"], me["y"])
    ours = m.comp_of(mx, my) if m.ok(mx, my) else None
    doors: list[dict[str, Any]] = []
    for e in m.exits:
        dest, stand = e.get("dest"), e.get("stand")
        if not dest or dest == map_id or not stand or atlas.kind(dest) not in LEAVE_KINDS:
            continue
        if allowed is not None and not allowed(int(dest)):
            continue
        if ours is not None and m.comp_of(int(stand[0]), int(stand[1])) != ours:
            continue
        if math.hypot(stand[0] - boss["x"], stand[1] - boss["y"]) < keep:
            continue
        doors.append(e)

    def steps(e: dict[str, Any]) -> float:
        return math.hypot(e["stand"][0] - me["x"], e["stand"][1] - me["y"])
    nearest = min(doors, key=steps, default=None)
    if nearest is None or prefer is None or prefer(int(nearest["dest"])):
        return nearest
    liked = [e for e in doors if steps(e) <= steps(nearest) + DOOR_DETOUR and prefer(int(e["dest"]))]
    return min(liked, key=steps, default=nearest)


def _wait_for(bot: Bot, now: float) -> float:
    """This wait away: the first one, or the last one doubled while we keep coming back to the boss
    (back less than AWAY_RESET ago), up to the most (away_times)."""
    first, most = away_times(bot.p)
    back = bot.__dict__.get("boss_back_at")
    if back is None or now - back > AWAY_RESET:
        return first
    return min(most, 2 * bot.__dict__.get("boss_wait", first))


def leave_for_a_while(bot: Bot, map_id: int, boss: dict[str, Any], keep: float,
                      done: Callable[[], bool] | None = None) -> bool:
    """Leave a boss behind: out through a door far from it, wait on the other side, then back to
    the farm. The wait is boss_away_first seconds, doubled each time the boss is still there on the
    way back, up to boss_away_most. With boss_away_farm the walk to the door fights what it meets
    (none near a boss) and the wait farms the map, when may_farm; else the wait fights back only
    what attacks us. done (the farm's end) ends the wait early. Never in a dungeon (its visit can't
    be left) nor when no door is far enough from the boss. True when we left."""
    if getattr(bot, "in_instance", False):
        return False
    farm = bool(bot.p.get("boss_away_farm", True))
    me = bot.snap()["self"]
    door = way_out(map_id, me, boss, keep, prefer=(lambda d: may_farm(bot, d, map_id)) if farm else None,
                   allowed=lambda d: poisonmap.boss_door(bot, map_id, d))
    if door is None:
        return False
    now = bot.clock.time()
    wait = _wait_for(bot, now)
    dest = int(door["dest"])
    bot.log(_("{boss} (a boss) keeps coming back - leaving for {map} for {n} s",
              boss=boss["name"], map=atlas.label(dest), n=int(wait)), speak=True)
    note(bot, "leave", boss, math.hypot(boss["x"] - me["x"], boss["y"] - me["y"]), map_id)
    cell = (door["stand"][0], door["stand"][1])
    from . import bossflight
    # (the class's own skills on the way, when we do walk off from a boss close by)
    flight = bossflight.start(bot, boss) if math.hypot(boss["x"] - me["x"], boss["y"] - me["y"]) < keep else None
    with bot.timed("search"), keepoff.around(bot, _way_round(bot, (map_id, boss, keep))):
        # Through the door chosen above: travel alone takes the shortest way to that map, which on
        # a map with two doors to it may be the one by the boss. The planned way only if the walk
        # to the door didn't take us there. Both go round the boss, as a walk-off does.
        with bossflight.walking(bot, flight):
            walked = bot.leave_fighting(cell) if farm else _to_door(bot, cell, flight)
        if walked != "map" or bot.map_id() != dest:
            bot.travel(dest)
    if bot.map_id() == map_id:
        return False
    poisonmap.away_round(bot)       # (off a poisoned map farmed: the beast comes off for the wait)
    bot.__dict__["boss_wait"] = wait
    bot.__dict__["boss_flees"] = []
    dead = death_news(bot, str(boss.get("name") or ""))

    def over() -> bool:
        return (done is not None and done()) or dead()
    try:
        # (on the map the door leads to: a travel that ended elsewhere waits there, unfarmed)
        if farm and bot.map_id() == dest and may_farm(bot, dest, map_id) and getattr(bot, "farm_top_hp", 0):
            bot.farm_away(map_id, wait, over)
        else:
            if farm and not may_farm(bot, dest, map_id):
                bot.log(_("not farming {map} meanwhile: it is a town, or the map data says its monsters are "
                          "too strong", map=atlas.label(dest)))
            elif farm and bot.map_id() == dest:
                bot.log(_("not farming {map} meanwhile: nothing fought on the farm yet to judge its "
                          "monsters by", map=atlas.label(dest)))
            _stand_by(bot, wait, over)
    finally:
        bot.__dict__["boss_back_at"] = bot.clock.time()
    if done is not None and done():
        return True                   # the farm is over: its own end takes it from here
    if dead.heard:
        bot.log(_("the game says {boss} is dead: back to the farm without waiting any longer", boss=boss["name"]),
                speak=True)
    if bot.map_id() != map_id:        # (a trip to town during the wait came back already)
        bot.log(_("back to {map}", map=atlas.label(map_id)))
        with bot.timed("search"):
            bot.travel(map_id)
    bot.set_modes()
    return True


def _to_door(bot: Bot, cell: tuple[float, float], flight: Flight | None) -> str:
    """The walk to a door that fights nothing on the way, stopped only for the class's hide or jump."""
    from . import bossflight
    near = flight.near() if flight is not None else None
    for _stop in range(bossflight.STOPS):
        walked = bot.walk_to(cell, map_change=True, near=near)
        if walked != "near" or flight is None or not flight.act():
            return walked
    return bot.walk_to(cell, map_change=True)


def boxed_in(bot: Bot, snap: dict[str, Any], map_id: int, done: Callable[[], bool] | None = None) -> bool:
    """The patrol found no cell clear of the bosses it keeps away from: its next walk went to a cell
    at random, which could be next to the boss. Leave the nearest boss behind for a while instead
    (leave_for_a_while) - one in sight, or seen within BOXED_SEEN (one gone from sight for longer may
    be dead: its death said before the wait began, the wait would never hear it), and near enough to
    take the patrol's room (within boss_distance + BOXED_REACH of us: elites alone, with a boss far
    off, are no reason to go). False - the patrol goes on as before - with boss_leave off, in a
    dungeon, with no such boss, when the way out failed (then not tried again for STUCK_FOR)."""
    keep = bot.p.get("boss_distance", 40)
    now = bot.clock.time()
    if (not keep or not bot.p.get("boss_leave", True) or getattr(bot, "in_instance", False)
            or now < bot.__dict__.get("boxed_until", 0.0)):
        return False
    me = snap["self"]
    seen = [b for b in in_sight(snap)] or [{"name": v[5], "x": v[1], "y": v[2]} for v in _seen(bot).values()
                                          if v[0] == map_id and v[6] and now - v[4] <= BOXED_SEEN]

    def dist(b: dict[str, Any]) -> float:
        return math.hypot(b["x"] - me["x"], b["y"] - me["y"])
    seen = [b for b in seen if dist(b) <= keep + BOXED_REACH]
    if not seen:
        return False
    boss = min(seen, key=dist)
    note(bot, "boxed in", boss, dist(boss), map_id)
    if leave_for_a_while(bot, map_id, boss, float(keep), done=done):
        return True
    bot.__dict__["boxed_until"] = now + STUCK_FOR     # no way out: not looked for again at every patrol walk
    return False


def killed_by_boss(bot: Bot, map_id: int) -> str | None:
    """The boss that had a hand in the death we are back from on this map, else None: its last hit
    on us landed within BOSS_LAST_HIT of the last hit anything landed on us (the death, as near as
    the casts tell: a field boss's one hit, then death within ~3 s), and within BOSS_DEATH_WINDOW of
    now (a respawn takes a while). A boss that struck once, long before a monster killed us, is
    not it. fieldnotes.Struck keeps both hits across the map change; asked once per death."""
    notes: fieldnotes.Struck | None = getattr(bot, "struck_notes", None)
    if notes is None or notes.last_boss is None:
        return None
    when, name, where = notes.last_boss
    notes.last_boss = None    # (one look per death)
    last = notes.last_landed if notes.last_landed is not None else when
    if where != map_id or last - when > BOSS_LAST_HIT or bot.clock.time() - when > BOSS_DEATH_WINDOW:
        return None
    return name


def after_death(bot: Bot, map_id: int, done: Callable[[], bool] | None = None) -> bool:
    """Back from a death on the farm's map that a boss had a hand in (killed_by_boss): wait in town
    before going back, as a wait away from a boss (its time doubled each time it is still there, cut
    short by the news of its death or the farm's end). The bot went straight back and died to the
    same boss six times in three hours. False (straight back, as before) with boss_leave off or
    boss_distance 0, in a dungeon, with no such death, or when the game brought us back on the farm's
    map itself (a map or crystal respawn: the farm loop's keep_away deals with the boss there). A
    death or a lost fight during the wait ends it: the farm loop takes over. True when it waited."""
    name = killed_by_boss(bot, map_id)
    if (name is None or getattr(bot, "in_instance", False) or not bot.p.get("boss_leave", True)
            or not bot.p.get("boss_distance", 40) or bot.map_id() == map_id):
        return False
    now = bot.clock.time()
    wait = _wait_for(bot, now)
    bot.log(_("{boss} (a boss) killed us on {map} - waiting {n} s before going back",
              boss=name, map=atlas.label(map_id), n=int(wait)), speak=True)
    note(bot, "death wait", {"name": name}, None, map_id)
    dead = death_news(bot, name)

    def over() -> bool:
        return (done is not None and done()) or dead()
    try:
        _stand_by(bot, wait, over)
    except (Respawned, LosingFight):
        pass                  # (the farm loop goes on from wherever this left us)
    finally:
        bot.__dict__["boss_wait"] = wait
        bot.__dict__["boss_back_at"] = bot.clock.time()
    if dead.heard:
        bot.log(_("the game says {boss} is dead: back to the farm without waiting any longer", boss=name),
                speak=True)
    return True


def death_said(boss: str) -> re.Pattern[str] | None:
    """What the news says when this boss dies: its death line (deaths); for a boss without one, its
    name then "Damn" at the start of the line, as the first lines seen in game went. None: no name."""
    name = _key(boss)
    if not name:
        return None
    return deaths().get(name) or re.compile(r"^\s*%s\s*:\s*damn\b" % r"\s+".join(map(re.escape, name.split())), re.I)


class DeathNews:
    """Called during a wait away: True once the game's news has said this boss died, since the wait
    began. The chat is read every NEWS_EVERY seconds at most; an agent without the chat, or one that
    doesn't answer for a moment, only leaves the wait as long as it was."""

    def __init__(self, bot: Bot, boss: str) -> None:
        self.bot, self.heard = bot, False
        self.said = death_said(boss)
        self.mark: int | None = None
        self.looked = bot.clock.time()
        if self.said is not None:
            self._read()              # only what is said from now on

    def _read(self) -> list[dict[str, Any]]:
        """The news since the last read; none the first time (it only sets where to read from)."""
        try:
            got = self.bot.a.json("chat %d" % (self.mark or 0))
        except Exception:             # no chat in this agent, a game busy for a moment: never a crash
            return []
        first = self.mark is None
        self.mark = int(got.get("last") or self.mark or 0)
        return [] if first else list(got.get("chat") or [])

    def __call__(self) -> bool:
        if self.heard or self.said is None:
            return self.heard
        now = self.bot.clock.time()
        if now - self.looked < NEWS_EVERY:
            return False
        self.looked = now
        for line in self._read():
            if (line.get("channel") == DEATH_CHANNEL and not line.get("name")
                    and self.said.search(str(line.get("text") or ""))):
                self.heard = True
        return self.heard


def death_news(bot: Bot, boss: str) -> DeathNews:
    return DeathNews(bot, boss)


class Sighting:
    """A boss seen on a map: when last (seen), and whether the game has said since that it died."""

    def __init__(self, bot: Bot, boss: str) -> None:
        self.bot, self.boss = bot, boss
        self.seen = bot.clock.time()
        self.news = death_news(bot, boss)
        self.heard: float | None = None       # when its death was said with a boss of that name in front of us

    def again(self) -> None:
        """It is in sight, alive. The news names no map: one still alive DEATH_SHOWS after a death was
        said isn't the one that died, and its own death is listened for from now on."""
        self.seen = self.bot.clock.time()
        if not self.news():
            return
        if self.heard is None:
            self.heard = self.seen
        elif self.seen - self.heard > DEATH_SHOWS:
            self.news, self.heard = death_news(self.bot, self.boss), None

    def dead(self) -> bool:
        return self.news()


def _stand_by(bot: Bot, wait: float, done: Callable[[], bool] | None) -> None:
    """The wait without farming: fight back what attacks us, until the wait or the farm is over."""
    end = bot.clock.time() + wait
    while bot.clock.time() < end and not (done is not None and done()):
        if bot.attackers():
            bot.fight_back()
        bot.sleep(1.0)


def main():
    """Say which names in data/bosses.json the game's text doesn't describe as a super monster."""
    known = _from_texts(os.path.join(paths.DATA, "game_texts.json"))
    if not known:
        raise SystemExit("no monster descriptions found in data/game_texts.json")
    missing = [n for n in names() if n not in known]
    print("%d bosses, %d not found in the game's text%s" % (len(names()), len(missing),
                                                            (": " + ", ".join(missing)) if missing else ""))
    gone = sorted(n for n in others() if n not in known)
    new = sorted(n for n in known if n not in others() and n not in names())
    print("%d other super monsters%s%s" % (len(others()), ("; not in the game's text: " + ", ".join(gone)) if gone else "",
                                           ("; not listed: " + ", ".join(new)) if new else ""))
    print(death_check())


def death_check() -> str:
    """Which field bosses have no death line, and which death lines are for no boss: the demonized
    ones are the Demon World's, which the game says nothing of."""
    lines, faults = _death_table()
    plain = [n for n in names() if not n.startswith("demonized ")]
    silent = [n for n in plain if n not in lines]
    strays = [n for n in lines if n not in names()]
    out = "%d field bosses, %d without a death line%s" % (len(plain), len(silent),
                                                          (": " + ", ".join(silent)) if silent else "")
    out += "; death lines for no boss: " + ", ".join(strays) if strays else ""
    return out + ("; " + "; ".join(faults) if faults else "")


if __name__ == "__main__":
    main()
