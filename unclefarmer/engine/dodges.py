"""The strikes that follow a dodge, for a player who ticks them (use_dodge_skills): the Warrior's
Suppress ("used when the target dodged the last attack") and the Orc's Vengeance ("after dodging an
enemy attack"). The game's cast reports say of each target hit what happened: result & 7 == 2 is a
dodge, as the game's own combat announcer reads it. Which skill follows which dodge is the class
profile's (classplay TARGET_DODGED, WE_DODGED); the skill book asks here whether one is open now."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

DODGED = 2                  # result & 7 of a hit row: dodged
TARGET = "target_dodged"    # the classplay rule kinds
OURS = "we_dodged"
KINDS = (TARGET, OURS)
VENGEANCE_WINDOW = 3.0      # s after our dodge the strike is open (the game's own time isn't measured)
SUPPRESS_KEPT = 10.0        # s: a dodged attack of ours older than this is no opening any more


class Dodges:
    """Who dodged whom lately, for one skill book."""

    def __init__(self) -> None:
        self.target: tuple[int, float] | None = None   # (the monster that dodged our last attack, when)
        self.ours_at: float | None = None              # when we last dodged a monster's attack, not answered

    def own_cast(self, target: int | None, hits: Sequence[Sequence[int]], t: float) -> bool:
        """One of our casts: it is our last one now. True when its target dodged it."""
        dodged = target is not None and any(h[0] == target and h[1] & 7 == DODGED for h in hits)
        self.target = (target, t) if dodged and target is not None else None
        return dodged

    def monster_cast(self, c: dict[str, Any], me_id: int | None) -> bool:
        """Someone else's cast. True when it is a monster's that we dodged."""
        caster = c.get("caster")
        if me_id is None or not isinstance(caster, int) or caster >= 0:
            return False
        rows: list[list[int]] = c.get("hits") or []
        if not any(len(h) >= 2 and h[0] == me_id and h[1] & 7 == DODGED for h in rows):
            return False
        self.ours_at = c["t"] / 1000.0
        return True

    def open(self, kind: str, target: int | None, now: float) -> bool:
        """The strike of this kind can go now, at this target."""
        if kind == TARGET:
            held = self.target
            return held is not None and held[0] == target and now - held[1] <= SUPPRESS_KEPT
        return self.ours_at is not None and now - self.ours_at <= VENGEANCE_WINDOW

    def pressed(self, kind: str) -> None:
        """The strike was pressed: one for each dodge."""
        if kind == TARGET:
            self.target = None
        else:
            self.ours_at = None

    def forget(self, mid: int) -> None:
        """A dead monster: its id goes to the next one."""
        if self.target is not None and self.target[0] == mid:
            self.target = None

    def clear(self) -> None:
        """Another map."""
        self.target = self.ours_at = None
