"""The part of a farming map where its field boss may appear: kept out of while the boss is around.

The map data marks it (atlas zones of kind "boss"). A farm used to leave it alone for good, boss or
no boss: a quarter of blood red castle, right across its middle, so that a patrol stayed on one side
of the map for hours; and nearly the whole of mysterious tomb, abandoned factory or Flame Cave,
whose ordinary monsters live in it, where the bot fought little more than what attacked it.

Now the zone is farmed like the rest of the map, and shut - no target in it but what attacks us, no
patrol cell - from the moment a boss is in sight until the game says it is dead (bosses.death_news),
or it hasn't been seen for SHUT_FOR seconds. Keeping away from the boss itself is as before
(bosses.keep_away): wherever it stands, no fight near it, and off when it comes close.

The zone stays shut all along when the farm asks for it (bosses=avoid), in a dungeon, and on any map
that isn't an ordinary field: the bot knows the field bosses by name (data/bosses.json), not every
boss of those places, and would take one it doesn't know for a monster like another.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

from .. import atlas
from . import bosses
from ..i18n import _
from .botparts.base import snap_map

if TYPE_CHECKING:
    from .bot import Bot

SHUT_FOR = 300.0        # seconds without seeing the boss before its zone is farmed again

Rect = tuple[float, float, float, float]


@dataclass
class _Sighting:
    """A boss seen on a map: when last, and whether the game has said since that it died."""
    seen: float
    dead: bosses.DeathNews


def always_shut(map_id: int, asked: bool, instance: bool) -> bool:
    """The zone is kept out of all along: the farm asks for it, or the place isn't an ordinary field."""
    return asked or instance or atlas.kind(map_id) != "field"


class BossZone:
    """The boss zones of the map being farmed. avoid is the farm's own list of rectangles to keep out
    of (Bot.farm hands it to everything that chooses a target or a cell): the zones are put in it and
    taken out of it here, in place."""

    def __init__(self, bot: Bot, map_id: int, avoid: list[Rect], always: bool) -> None:
        self.bot, self.map_id, self.avoid = bot, map_id, avoid
        self.rects: list[Rect] = [z["rect"] for z in atlas.zones(map_id, ("boss",))]
        self.always = always
        self.shut = False
        # by map, for the whole run: a plan starts its farm again every few minutes, and a boss seen
        # just before is still there
        everywhere: dict[int, dict[str, _Sighting]] = bot.__dict__.setdefault("boss_sightings", {})
        self.sightings = everywhere.setdefault(map_id, {})
        if always or self._still_around():
            self._set(True)

    def _set(self, shut: bool) -> None:
        self.shut = shut
        if shut:
            self.avoid.extend(self.rects)
        else:
            for rect in self.rects:
                self.avoid.remove(rect)

    def _still_around(self) -> bool:
        now = self.bot.clock.time()
        return any(now - s.seen <= SHUT_FOR for s in self.sightings.values())

    def look(self, snap: dict[str, Any]) -> None:
        """What this reading of the game changes: a boss in sight shuts the zone; its death, or
        SHUT_FOR without it, opens it again. Said in the log."""
        if self.always or not self.rects or snap_map(snap) != self.map_id:
            return
        now = self.bot.clock.time()
        here = self._note(snap, now)
        over = ""
        for name, sighting in list(self.sightings.items()):
            if name in here:
                continue
            if sighting.dead():
                over = _("{boss} is dead - farming the boss zone again", boss=name)
            elif now - sighting.seen > SHUT_FOR:
                over = _("{boss} not seen for {n} min - farming the boss zone again", boss=name,
                         n=int(SHUT_FOR // 60))
            else:
                continue
            del self.sightings[name]
        shut = bool(self.sightings)
        if shut == self.shut:
            return
        self._set(shut)
        self.bot.log(_("keeping out of the boss zone while {boss} is around", boss=next(iter(self.sightings)))
                     if shut else over)

    def _note(self, snap: dict[str, Any], now: float) -> set[str]:
        """The bosses in sight, noted. One alive in front of us isn't the one the game said is dead
        (it names no map): its death is listened for from now on."""
        here: set[str] = set()
        for boss in bosses.in_sight(snap):
            name = str(boss.get("name") or "")
            here.add(name)
            sighting = self.sightings.get(name)
            if sighting is None or sighting.dead():
                self.sightings[name] = _Sighting(now, bosses.death_news(self.bot, name))
            else:
                sighting.seen = now
        return here
