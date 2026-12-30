"""The map knowledge: every map, its exits, where monsters spawn, and ready patrol loops.

Built from the game's own map table. Read-only data in the data folder.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

from . import datafile, jsonio as json, numerals
from .i18n import _

if TYPE_CHECKING:
    from .atlaslib import MapModel

_maps: dict[int, dict[str, Any]] | None = None
_farms: dict[int, dict[str, Any]] | None = None
_models: dict[int, "MapModel"] = {}
_lock = threading.Lock()


def maps() -> dict[int, dict[str, Any]]:
    """Every map, from data/atlas.json - the one file the program can't do without: a missing or
    broken one raises datafile.DataFileError, which says so."""
    global _maps
    if _maps is None:
        raw: object = datafile.read("atlas.json", dict).get("maps")
        if not json.is_object(raw):
            raise datafile.DataFileError("data/atlas.json has no maps: reinstall or update Uncle Farmer")
        _maps = {int(k): v for k, v in raw.items()}
    return _maps


def farms() -> dict[int, dict[str, Any]]:
    """The ready patrol loops of each map (data/farms.json); none without the file: a random patrol."""
    global _farms
    if _farms is None:
        raw: dict[str, dict[str, Any]] = datafile.read_or("farms.json", dict, {})
        _farms = {int(k): v for k, v in raw.items()}
    return _farms


def name(mid: int | str) -> str:
    m = maps().get(int(mid))
    return m["name"] if m else str(mid)


def label(mid: int | str) -> str:
    """'Wolf Prairie (5121)' - names repeat across maps, so the id always goes with it."""
    return "%s (%s)" % (name(mid), mid)


def model(mid: int | str) -> "MapModel":
    """The walkable grid of a map (loads in about half a second, then cached).

    A long travel or survey meets every map on the way, and each model is several MB: only the
    few most recently used are kept, the one unused the longest is dropped (a new run loads it again
    if needed)."""
    from . import atlaslib
    mid = int(mid)          # "5302" and 5302 are the same map: one cached model, not two
    with _lock:
        if mid in _models:
            _models[mid] = _models.pop(mid)         # used just now: last in line to be dropped
        else:
            layer = maps().get(mid, {}).get("reading") == "layer"
            _models[mid] = atlaslib.MapModel(mid, layer_aware=layer)
            if len(_models) > 8:
                _models.pop(next(iter(_models)))
        return _models[mid]


def open_model(mid: int | str, kinds: frozenset[str]) -> "MapModel":
    """model(mid) with the danger zones of these kinds walkable: for walking out of one."""
    base = model(mid)
    if not kinds or not base.has_zones:
        return base
    return base.opened(kinds)


def zones(mid: int | str, kinds: tuple[str, ...] = ("monster", "elite", "boss")) -> list[dict[str, Any]]:
    return [z for z in maps().get(int(mid), {}).get("spawn", {}).get("zones", []) if z["kind"] in kinds]


# The city maps' spawn areas with nothing in them on most days: the town's ducks and hens ("inside the
# city") and the events' beasts (Jade Rabbit, Nian). Nothing is assumed from them: what is there is seen.
OCCASIONAL_ZONES = ("城内", "玉兔", "年兽")


def lasting_zones(mid: int | str) -> list[dict[str, Any]]:
    """The map's areas where monsters spawn all year (OCCASIONAL_ZONES left out)."""
    return [z for z in zones(mid) if not any(word in z.get("label", "") for word in OCCASIONAL_ZONES)]


def spawn_near(mid: int | str, x: float, y: float, margin: float) -> bool:
    """True when the tile at (x, y) is in, or within margin of, an area where monsters spawn all year."""
    for zone in lasting_zones(mid):
        x1, y1, x2, y2 = zone["rect"]
        if x1 - margin <= x <= x2 + margin and y1 - margin <= y <= y2 + margin:
            return True
    return False


_safe: dict[int, list[list[Any]]] | None = None


def safe_zone_rows(mid: int | str) -> list[list[Any]]:
    """A map's safe zones as [x1, y1, x2, y2, kind, label] rows (kind: town, exit_front, exit or
    other), from data/safe_zones.json - every z=-3 row of the game's map table,
    built offline. Without that file: the atlas's town zones only."""
    global _safe
    if _safe is None:
        raw: dict[str, list[list[Any]]] | None = datafile.read_or("safe_zones.json", dict, None)
        if raw is not None:
            _safe = {int(k): v for k, v in raw.items()}
        else:
            _safe = {k: [[*r[1:5], "town", r[0]] for r in v.get("towns", []) if len(r) >= 5]
                     for k, v in maps().items()}
    return _safe.get(int(mid), [])


def safe_zones(mid: int | str) -> list[tuple[int, int, int, int]]:
    """A map's safe zones as (x1, y1, x2, y2) tile rectangles, ends included. The client marks
    every cell of a z=-3 map row safe (game.i: area value -3.0 -> L.i = 1, never cleared): towns
    and villages, the zones in front of exits, ride maps. Standing there an attack key only says
    "Safe zone disabled skills"; a creature standing in one can't be fought either (the city's
    street guards, 2026-11-13)."""
    return [(int(r[0]), int(r[1]), int(r[2]), int(r[3])) for r in safe_zone_rows(mid) if len(r) >= 4]


def in_safe_zone(mid: int | str, x: float, y: float) -> bool:
    """True when the tile at (x, y) is in one of the map's safe zones. Positions round to the
    nearest tile, as the game's own cell lookups do ((raw + 500) / 1000)."""
    cx, cy = int(x + 0.5), int(y + 0.5)
    return any(x1 <= cx <= x2 and y1 <= cy <= y2 for x1, y1, x2, y2 in safe_zones(mid))


def in_town(mid: int | str, x: float, y: float) -> bool:
    """True when the tile at (x, y) is inside a city or village: its safe zone, not the strips in
    front of the map's exits. Monsters may be listed for the map all the same (a city's ducks)."""
    cx, cy = int(x + 0.5), int(y + 0.5)
    return any(len(r) >= 5 and r[4] == "town" and r[0] <= cx <= r[2] and r[1] <= cy <= r[3]
               for r in safe_zone_rows(mid))


def leads_to(mid: int | str, there: int) -> bool:
    """True when a door of map mid opens on map there: one step away, on foot."""
    return any(e.get("dest") == there for e in maps().get(int(mid), {}).get("exits", []))


_kinds: dict[int, str] | None = None

def kind_words(k: str | None) -> str:
    """What a map kind means, for the player ("" for an ordinary farming field)."""
    return {"dungeon": _("dungeon - you leave by its chest, not on foot"),
            "dungeon?": _("probably a dungeon - no way out on foot"),
            "secret_room": _("secret room (timed practice)"), "gang": _("gang map"),
            "wedding": _("wedding map"), "arena": _("arena"), "fishing": _("fishing lake"),
            "test": _("test map"), "event": _("minigame map"),
            "instance": _("closed map - no way in or out on foot"),
            "town": _("town"), "transit": _("road")}.get(k or "", "")


def kind(mid: int | str) -> str | None:
    """What sort of map it is, from the game's own data:
    dungeon, dungeon?, field (an ordinary farming map), town, transit, secret_room, gang, wedding,
    arena, fishing, test or instance. None for a map not in the table."""
    global _kinds
    if _kinds is None:
        raw: dict[str, Any] = datafile.read_or("map_kinds.json", dict, {})
        _kinds = {int(k): str(v["kind"]) for k, v in raw.items()
                  if k.isascii() and k.isdigit() and json.is_object(v) and "kind" in v}
    return _kinds.get(int(mid))


ALL_EDGES = {"north", "south", "east", "west"}


def is_ride(mid: int | str) -> bool:
    """A map the game carries us off by itself, on a timer: an airship's flight hall (the 5x5
    "Central Kingdom", "Loki Union" and "Garth Empire" maps an airship lands us on, whose one exit
    is the whole map), a cable car, a tutor cut scene. Walking there does nothing and every step
    may be refused: the bot waits for the game to move it on. From the map data, not a list of
    ids: an exit on all four edges at once, or covering the whole map, is no door but the timer's
    way out."""
    m = maps().get(int(mid))
    if not m:
        return False
    if "cable car" in str(m.get("name", "")).lower():
        return True
    exits: list[dict[str, Any]] = [e for e in m.get("exits", []) if e.get("dest") is not None]
    if not exits:
        return False
    w, h = m.get("w", 0), m.get("h", 0)

    def whole(e: dict[str, Any]) -> bool:
        r = e.get("rect") or (0, 0, 0, 0)
        covers = r[0] <= 1 and r[1] <= 1 and r[2] >= w and r[3] >= h
        return covers or ALL_EDGES <= set(str(e.get("side", "")).split())
    return all(whole(e) for e in exits)


def farming_maps() -> list[tuple[int, str, str]]:
    """Maps that have monster zones, as (id, label, summary): ordinary farming fields first, then
    dungeons, secret rooms and the rest, each saying what it is."""
    out: list[tuple[int, str, str]] = []
    for mid, m in maps().items():
        zs = zones(mid)
        if not zs:
            continue
        sp = m["spawn"]
        bits: list[str] = []
        if kind_words(kind(mid)):
            bits.append(kind_words(kind(mid)))
        if sp.get("levels"):
            bits.append("lv " + ",".join(str(v) for v in sp["levels"][:6]))
        if sp.get("has_elite"):
            bits.append("elites")
        if sp.get("has_boss"):
            bits.append("boss")
        out.append((mid, label(mid), ", ".join(bits)))
    out.sort(key=lambda t: (kind(t[0]) not in (None, "field"), t[1].lower()))
    return out


# The game's own rule: monsters from 9 levels below you to 5 above give full experience and full loot.
LEVEL_BELOW = 9
LEVEL_ABOVE = 5


def fitting_levels(mid: int | str, level: int) -> list[int]:
    """The map's monster levels that give a character of this level full experience and loot."""
    levels: list[int] = maps()[int(mid)]["spawn"].get("levels") or []
    return [v for v in levels if level - LEVEL_BELOW <= v <= level + LEVEL_ABOVE]


def maps_for_level(level: int, fields_only: bool = False) -> list[tuple[int, str, str]]:
    """Farming maps with monsters that give full experience and loot at this level: ordinary fields
    first, then the others, each group with the highest fitting monsters first (more experience).
    Never the game makers' test maps (no way in for a player: map 400 lists every level from 10 to
    100). fields_only: the ordinary fields alone."""
    out = [t for t in farming_maps() if fitting_levels(t[0], level) and kind(t[0]) != "test"
           and (not fields_only or kind(t[0]) in (None, "field"))]
    out.sort(key=lambda t: (kind(t[0]) not in (None, "field"), -max(fitting_levels(t[0], level)),
                            t[1].lower()))
    return out


def all_maps() -> list[tuple[int, str]]:
    return sorted(((mid, label(mid)) for mid in maps()), key=lambda t: t[1].lower())


def homonyms(text: object) -> list[int]:
    """The maps whose name is exactly this text (case aside): several when a name is shared, which
    resolve() can't choose between (a map with exits is taken before one without, as it does)."""
    want = str(text).strip().lower()
    hits = [mid for mid, m in maps().items() if m["name"].strip().lower() == want]
    return [mid for mid in hits if maps()[mid].get("exits")] or hits


def resolve(text: object) -> int | None:
    """A map id from '5121', 'Wolf Prairie' or 'Wolf Prairie (5121)'. None if unknown/ambiguous.
    A name that has brackets of its own ('church (wedding)') is a name before it is a label."""
    text = str(text).strip()
    if "(" in text:
        whole = homonyms(text)
        if len(whole) == 1:
            return whole[0]
    if text.endswith(")") and "(" in text:
        text = text[text.rindex("(") + 1:-1]
    number = numerals.to_int(text)             # not "\u00b2": it is no number
    if number is not None:
        return number if number in maps() else None
    hits = homonyms(text)
    return hits[0] if len(hits) == 1 else None


def monster_area(mid: int | str) -> list[float] | None:
    """The bounding box of the map's ordinary monster zones, or of all zones if it has none."""
    zs = zones(mid, ("monster",)) or zones(mid)
    if not zs:
        return None
    return [min(z["rect"][0] for z in zs), min(z["rect"][1] for z in zs),
            max(z["rect"][2] for z in zs), max(z["rect"][3] for z in zs)]


_short: dict[str, dict[str, Any]] | None = None


def _cells(loop: list[str]) -> list[tuple[int, int]]:
    """Cells written as "x|y"."""
    out: list[tuple[int, int]] = []
    for c in loop:
        x, y = c.split("|")
        out.append((int(x), int(y)))
    return out


def patrol_loop(mid: int | str, variant: str) -> list[tuple[int, int]] | None:
    """A ready patrol lap ('full', 'quick' or 'short') as a list of cells, or None."""
    if variant == "short":
        global _short
        if _short is None:
            short: dict[str, dict[str, Any]] = datafile.read_or("short_loops.json", dict, {})
            _short = short
        v = _short.get(str(int(mid)))
        return _cells(v["loop"]) if v else None
    f = farms().get(int(mid))
    if not f:
        return None
    v = f.get("variants", {}).get(variant)
    if not v or not v.get("loop"):
        return None
    if v.get("bad_hops"):
        return None     # it crosses a one-way gate the wrong way somewhere: random patrol instead
    return _cells(v["loop"])


def edge_direction(mid: int, rect: tuple[float, float, float, float]) -> str | None:
    """Which way pushes off the map through an exit on its edge; None for an exit inside the map."""
    x0, y0, x1, y1 = rect
    w, h = maps()[mid]["w"], maps()[mid]["h"]
    if x1 - x0 <= y1 - y0:
        if x0 <= 3:
            return "left"
        if x1 >= w - 2:
            return "right"
    else:
        if y0 <= 3:
            return "up"
        if y1 >= h - 2:
            return "down"
    return None
