"""Field-log lines for what the day log can't show a player's report: every monster cast that
struck us or our pet (kind "struck"), and every stuck walk with the last cast that struck us
(kind "stuck").

Some monsters hold a character still for about 3 s and the game shows it nowhere: no debuff on
the R key, nothing in the character's state, no text for the skill (Pester of ghosts, dark souls,
Undead and Wraiths, Scare of the Jack-O'-Lantern, Sigh of Death of the Necro; spells still go,
only walking stops). A walk that stops then looks stuck: the bot counts it and steps aside at
random. With these two lines side by side, a player's log tells a stun from a real wall. Agent 85
adds how fast the game would walk us then ("speed", 0: not at all) and what its walk is doing
("moves"): whether a stun is told by a speed of 0 is what these lines are to show.

The casts come from the attackers' read (fighting._read_attackers), which asks for the last 4 s
every time: a cast is written once (by caster, time and skill)."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from typing import Any

from .. import applog

SEEN_MOST = 400          # casts remembered to write each once (the reads overlap)
DODGED = 2               # hit result & 7: the swing missed


def _name(entities: Sequence[dict[str, Any]] | None, eid: int) -> tuple[str | None, dict[str, Any] | None]:
    for e in entities or ():
        if e.get("id") == eid:
            return e.get("name"), e
    return None, None


class Struck:
    """The monster casts already written, and the last one that landed on us."""

    def __init__(self) -> None:
        self.seen: dict[tuple[Any, Any, Any], None] = {}
        self.last: tuple[float, str, str | None] | None = None   # (game time in s, skill, caster's name)
        # a field boss's last hit that landed on us: (game time in s, its name, the map). Kept across a
        # map change (forget): a death takes us to town, and bosses.after_death asks who killed us there.
        self.last_boss: tuple[float, str, int | None] | None = None
        self.last_landed: float | None = None    # (game time in s) the last hit anything landed on us: kept too

    def note(self, casts: Iterable[dict[str, Any]], me: dict[str, Any] | None, pets: set[int],
             entities: Sequence[dict[str, Any]] | None, who: str | None, map_id: int | None) -> None:
        """Write each new monster cast that struck us or our pet. me: our own state (id, x, y)."""
        me = me or {}
        me_id = me.get("id")
        if not isinstance(me_id, int):
            return
        for c in casts:
            caster = c.get("caster")
            if not isinstance(caster, int) or caster >= 0:
                continue
            on = self._on(c, me_id, pets)
            if on is None:
                continue
            key = (caster, c.get("t"), c.get("skill"))
            if key in self.seen:
                continue
            self.seen[key] = None
            if len(self.seen) > SEEN_MOST:
                for old in list(self.seen)[: SEEN_MOST // 2]:
                    del self.seen[old]
            self._write(c, caster, on, me, pets, entities, who, map_id)

    @staticmethod
    def _on(c: dict[str, Any], me_id: int, pets: set[int]) -> str | None:
        rows: list[list[Any]] = list(c.get("hits") or []) + list(c.get("targets") or [])
        ids = {row[0] for row in rows if row}
        if me_id in ids:
            return "me"
        if ids & pets:
            return "pet"
        return None

    def _write(self, c: dict[str, Any], caster: int, on: str, me: dict[str, Any], pets: set[int],
               entities: Sequence[dict[str, Any]] | None, who: str | None, map_id: int | None) -> None:
        aim = {me["id"]} if on == "me" else pets
        raw: list[list[Any]] = list(c.get("hits") or [])
        hits: list[list[Any]] = [h for h in raw if h and h[0] in aim]
        landed: list[list[Any]] = [h for h in hits if len(h) >= 2 and isinstance(h[1], int) and h[1] & 7 != DODGED]
        name, e = _name(entities, caster)
        dist = None
        if e is not None and isinstance(me.get("x"), (int, float)) and isinstance(me.get("y"), (int, float)):
            try:
                dist = round(math.hypot(e["x"] - me["x"], e["y"] - me["y"]), 1)
            except (KeyError, TypeError):
                dist = None
        skill = re.sub(r"^Level \d+ ", "", str(c.get("skill") or "")).strip() or None
        t = c.get("t")
        applog.field({
            "kind": "struck", "who": who, "map": map_id, "ms": t, "by": caster, "name": name,
            "skill": skill, "on": on, "dist": dist,
            "res": [h[1] & 7 for h in hits if len(h) >= 2 and isinstance(h[1], int)] if "hits" in c else None,
            "dmg": sum(h[2] for h in landed if len(h) >= 3 and isinstance(h[2], (int, float))),
        })
        # a swing that missed holds nothing; a cast named only in targets (no hit rows) may
        if on == "me" and isinstance(t, (int, float)) and skill and (landed or not hits):
            if self.last is None or t / 1000.0 >= self.last[0]:
                self.last = (t / 1000.0, skill, name)
        if on == "me" and landed and isinstance(t, (int, float)):
            self.last_landed = max(self.last_landed or 0.0, t / 1000.0)
        if on == "me" and landed and isinstance(t, (int, float)) and e is not None:
            from . import bosses          # (bosses imports the bot's parts, which import this)
            if bosses.is_boss(e) and (self.last_boss is None or t / 1000.0 >= self.last_boss[0]):
                self.last_boss = (t / 1000.0, str(name), map_id)

    def stuck(self, now: float, who: str | None, map_id: int | None, at: dict[str, Any], cell: Sequence[int],
              n: int, fighting: bool) -> None:
        """One stuck walk: where, toward what, how many in a row, and the last cast that struck us
        (how long before, which skill, whose)."""
        ago = by = skill = None
        if self.last is not None:
            ago = round(now - self.last[0], 1)
            skill, by = self.last[1], self.last[2]
        applog.field({
            "kind": "stuck", "who": who, "map": map_id, "ms": int(now * 1000),
            "at": [at.get("x"), at.get("y")], "to": list(cell), "n": n, "fight": fighting,
            "struck_ago": ago, "struck_skill": skill, "struck_by": by,
            "speed": at.get("speed"), "moves": at.get("moves"),
        })

    def forget(self) -> None:
        """Another map: ids mean other monsters, so the last cast that struck us is no longer a clue to
        what holds us here. The casts already written stay known: the next read asks for the last 4 s
        again, and would write the last map's casts a second time with this map's number and the
        name of whatever has that id here."""
        self.last = None
