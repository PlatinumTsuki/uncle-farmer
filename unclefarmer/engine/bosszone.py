"""The part of a farming map where its field boss may appear: kept out of while the boss is around.

The map data marks it (atlas zones of kind "boss"). A farm used to leave it alone for good, boss or
no boss: a quarter of blood red castle, right across its middle, so that a patrol stayed on one side
of the map for hours; and nearly the whole of mysterious tomb, abandoned factory or Flame Cave,
whose ordinary monsters live in it, where the bot fought little more than what attacked it.

Now the zone is farmed like the rest of the map, and shut - no target in it but what attacks us, no
patrol cell while there is one elsewhere - from the moment a boss is in sight until the game says it
is dead (bosses.death_news), or SHUT_FOR seconds on this map without seeing it: a trip to town, or a
wait on the next map, is no time spent looking. Keeping away from the boss itself is as before
(bosses.keep_away): wherever it stands, no fight near it, and off when it comes close.

The zone stays shut all along when the farm asks for it (bosses=avoid), in a dungeon, and on any map
that isn't an ordinary field: the bot knows the field bosses by name (data/bosses.json), not every
boss of those places, and would take one it doesn't know for a monster like another.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

from .. import atlas
from . import bosses
from ..i18n import _
from .botparts.base import snap_map

if TYPE_CHECKING:
    from .bot import Bot

SHUT_FOR = 300.0        # seconds on the map without seeing the boss before its zone is farmed again
LOOK_GAP = 30.0         # seconds between two looks that count as looking (a fight, a potion): no more
DEATH_SHOWS = 5.0       # seconds a boss the game said is dead may still look alive in front of us
ELITES = "精英"          # in a zone's label: elites spawn there (with the boss, in some boss zones)

Rect = tuple[float, float, float, float]


@dataclass
class _Sighting:
    """A boss seen on a map: the seconds spent there since without seeing it, whether the game has
    said since that it died, and when that was heard with the boss still in front of us."""
    dead: bosses.DeathNews
    unseen: float = 0.0
    heard: float | None = None


def always_shut(map_id: int, asked: bool, instance: bool) -> bool:
    """The zone is kept out of all along: the farm asks for it, or the place isn't an ordinary field."""
    return asked or instance or atlas.kind(map_id) != "field"


def _in_area(rect: Rect, area: Sequence[float] | None) -> bool:
    """The zone has a part in the area farmed (None: the whole map)."""
    return area is None or (rect[0] <= area[2] and rect[2] >= area[0] and rect[1] <= area[3] and rect[3] >= area[1])


class BossZone:
    """The boss zones of the map being farmed. avoid is the farm's own list of rectangles to keep out
    of (Bot.farm hands it to everything that chooses a target or a cell): the zones are put in it and
    taken out of it here, in place."""

    def __init__(self, bot: Bot, map_id: int, avoid: list[Rect], always: bool,
                 area: Sequence[float] | None = None) -> None:
        self.bot, self.map_id, self.avoid = bot, map_id, avoid
        self.rects: list[Rect] = [z["rect"] for z in atlas.zones(map_id, ("boss",)) if _in_area(z["rect"], area)]
        self.always = always
        self.shut = False
        self.looked: float | None = None      # when we last looked, on this map
        # by map, for the whole run: a plan starts its farm again every few minutes, and a boss seen
        # just before is still there
        everywhere: dict[int, dict[str, _Sighting]] = bot.__dict__.setdefault("boss_sightings", {})
        self.sightings = everywhere.setdefault(map_id, {})
        if always or self.sightings:
            self._set(True)

    def _set(self, shut: bool) -> None:
        self.shut = shut
        if shut:
            self.avoid.extend(self.rects)
        else:
            for rect in self.rects:
                self.avoid.remove(rect)

    def look(self, snap: dict[str, Any]) -> bool:
        """What this reading of the game changes: a boss in sight shuts the zone; its death, or
        SHUT_FOR without it, opens it again. Said in the log. True when it has just been shut."""
        if self.always or not self.rects:
            return False
        if snap_map(snap) != self.map_id:
            self.looked = None
            return False
        now = self.bot.clock.time()
        spent = 0.0 if self.looked is None else min(now - self.looked, LOOK_GAP)
        self.looked = now
        over = self._forget(self._note(snap, now), spent)
        shut = bool(self.sightings)
        if shut == self.shut:
            return False
        self._set(shut)
        self.bot.log(_("keeping out of the boss zone while {boss} is around", boss=next(iter(self.sightings)))
                     if shut else over)
        return shut

    def _note(self, snap: dict[str, Any], now: float) -> set[str]:
        """The bosses in sight, noted. One still alive a few seconds after the game said it died isn't
        the one that did (the news names no map): its own death is listened for from now on."""
        here: set[str] = set()
        for boss in bosses.in_sight(snap):
            name = str(boss.get("name") or "")
            here.add(name)
            sighting = self.sightings.get(name)
            if sighting is None:
                self.sightings[name] = _Sighting(bosses.death_news(self.bot, name))
            elif not sighting.dead():
                sighting.unseen = 0.0
            elif sighting.heard is None:
                sighting.heard = now
            elif now - sighting.heard > DEATH_SHOWS:
                self.sightings[name] = _Sighting(bosses.death_news(self.bot, name))
        return here

    def _forget(self, here: set[str], spent: float) -> str:
        """Let go of the bosses dead, or out of sight for too long; what to say of the last one."""
        over = ""
        for name, sighting in list(self.sightings.items()):
            if name in here:
                continue
            sighting.unseen += spent
            if sighting.dead():
                over = _("{boss} is dead - farming the boss zone again", boss=name)
            elif sighting.unseen > SHUT_FOR:
                over = _("{boss} not seen for {n} min - farming the boss zone again", boss=name,
                         n=int(SHUT_FOR // 60))
            else:
                continue
            del self.sightings[name]
        return over
