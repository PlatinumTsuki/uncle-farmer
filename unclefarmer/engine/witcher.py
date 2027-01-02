"""The Witcher's own choice (the game's Sorceress): what she attacks with while a talent makes her
damage stronger. Her class profile (classplay) names it, and everything here is hers alone."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from .combos import Combos, Skill


class View(Protocol):
    """What the choice sees of one pick (combat._PickView)."""

    skills: list[Skill]
    now: float

    def score(self, s: Skill) -> float: ...
    def in_range(self, s: Skill) -> bool: ...
    def area_hits(self, s: Skill) -> int: ...


def concentrated_pick(combos: Combos | None, v: View) -> Skill | None:
    """While a critical hit has made the damage stronger (combos: concentrate, Spiritual Concentration),
    the biggest direct attack ready, by its text's damage, an area one counted for each monster it
    would hit. Not a damage over time: its damage comes over far longer than those seconds. None when
    no such time runs, or with no direct attack in range."""
    check: Any = getattr(combos, "concentrated", None)      # (a test's book may hold a stand-in)
    if check is None or not check(v.now):
        return None
    best: Skill | None = None
    most = 0.0
    for s in v.skills:
        role = s.get("role")
        if role not in ("base_attack", "single_target", "aoe") or not v.in_range(s):
            continue
        worth = v.score(s) * (v.area_hits(s) if role == "aoe" else 1)
        if worth > most:
            best, most = s, worth
    return best
