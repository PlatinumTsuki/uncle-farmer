"""Zones where standing costs a lot of HP: three places of the game, each measured by hand.

A character in one of them loses 45 % of its maximum HP per pulse (and the pulses can come in
bursts), so getting out fast does not save an unprotected one: only never being there does. The
map model (atlaslib.MapModel) takes these cells out of the walkable ground, so the bot plans no
step in them.

A zone enters this table only after it was measured in the game at full HP (see the section
"Zones that cost 45 % of the maximum HP" of the game facts). Nothing here is read from the map's
ground type: the swamp's type is used by about eighty maps. A zone is found by its label in the
map table, or by a rectangle when the table does not label it.

No imports from the rest of the package: atlaslib imports this module."""

from __future__ import annotations

from dataclasses import dataclass

POISON = "poison"
FIRE = "fire"


@dataclass(frozen=True)
class Zone:
    map: int                                    # the map's id
    name: str                                   # the game's own name, for messages (never translated)
    kind: str                                   # POISON or FIRE
    label: str | None                           # the map table's label, lower case, or None
    rect: tuple[int, int, int, int] | None      # x1, y1, x2, y2 (inclusive), when there is no label
    margin: int                                 # cells the closed zone grows by in the map model
    talent: str | None                          # the talent that protects from it, if one does
    expected_cells: int                         # walkable cells it holds in today's map table
    measured: str                               # when it was measured (information only)


ZONES: tuple[Zone, ...] = (
    # Margit Rainforest: mud (not dangerous) surrounds it on every side; a hit was noted at y 191,
    # just outside the rectangle, hence a margin of one cell.
    Zone(5281, "Poison Swamp", POISON, "poison swamp", None, 1, "Poison Immunity", 1600, "2026-12-18"),
    # Volcanic cave: the lake surrounds narrow bridges and islands; growing it would cut the map.
    Zone(5242, "lava lake", FIRE, "lava lake", None, 0, None, 10942, "2026-12-18"),
    # Black Forest's courtyard: the map table paints 72 cells (label "bonfire") inside this box
    # of 110; the box is taken whole, plus a margin of one cell.
    Zone(5881, "bonfire", FIRE, None, (105, 286, 115, 295), 1, None, 110, "2026-12-18"),
)


def for_map(mid: int | str) -> tuple[Zone, ...]:
    """The zones of one map (usually none)."""
    mid = int(mid)
    return tuple(z for z in ZONES if z.map == mid)


@dataclass(frozen=True)
class PoisonedMap:
    """A map whose whole ground hurts like a zone does (45 % of max HP a pulse, in bursts). Never in
    ZONES - closing it would cut the map - but the bot goes in only protected (engine/poisonmap)."""
    map: int
    name: str                       # the game's own name, for messages (never translated)
    talent: str                     # protects from it (a fusion beast does too)
    doors_out: tuple[int, ...]      # the maps its safe ways out lead to
    measured: str                   # when it was said (information only)


# Polson Wetland (said by a player, 2026-12-19). Its safe ways out lead to Fertile Wilds (1061) and
# the sailing port (5143); the Underground Water Cave (5142) has one door, which leads back in.
POLSON = PoisonedMap(5141, "Polson Wetland", "Poison Immunity", (1061, 5143), "2026-12-19")
POISONED: tuple[PoisonedMap, ...] = (POLSON,)


def poisoned(mid: int | str | None) -> PoisonedMap | None:
    """The map's entry when its whole ground is poisoned, else None."""
    return None if mid is None else next((p for p in POISONED if p.map == int(mid)), None)
