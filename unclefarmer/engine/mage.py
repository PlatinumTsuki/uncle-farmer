"""The Mage's ice: its combos, the monsters its freeze holds still and Frost Nova to make room for a
channel. The Mage's class profile (classplay) attaches it to the skill book, and everything here is the
Mage's alone. What serves every class stays in combat.py: the choice by damage, and holding back a
channel a monster's next swing would break (SkillBook.channel_safe)."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from .combat import SkillBook
    from .combos import Rule, Skill

# The Mage's combos (combos.py says what each kind means).
MAGE_RULES: tuple[Rule, ...] = (
    {"talent": None, "then": ("Frost Nova", "Ice Lance"), "window": 4.5},   # frozen: 3x damage
    {"talent": None, "filler": "Ice Arrow"},
    {"talent": "Ice Finger", "keep": "Aqua Jet"},
    # one arrow into the jet condenses the target, and only when Ice Lance is there to use it
    {"talent": "Ice Finger", "while_on": ("Ice Arrow", "Aqua Jet"), "lasts": 6.0, "once": True,
     "lance": "Ice Lance"},
    {"talent": "Ice Finger", "then": ("Ice Arrow", "Ice Lance"), "if_on": ("Aqua Jet", 6.0)},  # condensed
    {"talent": "Ice Finger", "reset": ("Ice Arrow", "Ice Lance"), "keep_cd": True},   # a crit condenses too
    {"talent": "Ice Finger", "reset": ("Ice Orb", "Ice Lance"), "keep_cd": True},
    {"talent": "Freezing Cold", "cd_less": ("Ice Storm", 1.5)},
    {"talent": "Crisp Wisdom", "reset": ("*", "Ice Orb")},
)

# Frost Nova to make room (Phase 1b item 6, scored 2026-11-19 on two Mage nights): the Mage cast
# it 3 and 0 times a night. "When two or more monsters struck at us in the last 4 s and it is ready"
# would have cast it 132 and 99 times, before 237 and 159 Ice Arrows of which 129 and 73 broke
# (54% and 46%, against 37% and 28% of all). The 6 monsters our 3 Frost Novas froze swung at us 0
# times while frozen (4 had in the 5 s before): a frozen monster doesn't swing, so a channel needn't
# wait for it.
ROOM_ATTACKERS = 2       # monsters striking at us that make a freezing area skill worth its cooldown
FREEZE_TIME = 5.0        # seconds a freeze holds when the skill's text gives none


class View(Protocol):
    """What the ice sees of one pick (combat._PickView)."""

    skills: list[Skill]
    me: dict[str, Any]
    foes: list[dict[str, Any]]
    up: int
    now: float

    def score(self, s: Skill) -> float: ...
    def in_range(self, s: Skill) -> bool: ...


class MageIce:
    """What the Mage's ice needs from one skill book."""

    def __init__(self, book: SkillBook) -> None:
        self.book = book
        self.frozen: dict[int, float] = {}        # monster id -> until when our freeze holds it

    # ---------------------------------------------------------------- what the casts say
    def cast(self, info: Skill, hits: list[list[int]], t: float) -> None:
        """Our cast: a freezing one (Frost Nova) holds the monsters it struck until its time runs
        out; any other that hurt a frozen monster frees it ("dealing damage to the target will
        break its Frozen effect")."""
        struck = [h[0] for h in hits if h[0] < 0]
        if "freeze" in (info.get("effects") or ()):
            for mid in struck:
                self.frozen[mid] = t + (self.book.duration(info) or FREEZE_TIME)
            return
        for mid in struck:
            self.frozen.pop(mid, None)

    def saw(self, c: dict[str, Any]) -> None:
        """Someone else's cast: a frozen monster that strikes is frozen no longer, and one that
        another player's or our pet's cast hurt is freed."""
        if not self.frozen:
            return
        caster = c.get("caster")
        if isinstance(caster, int) and caster < 0:
            self.frozen.pop(caster, None)
            return
        for row in list(c.get("hits") or []) or list(c.get("targets") or []):
            if row and isinstance(row[0], int):
                self.frozen.pop(row[0], None)

    def gone(self, mid: int) -> None:
        """A dead monster's freeze goes with it: the game gives its id to the next one."""
        self.frozen.pop(mid, None)

    def forget_the_map(self) -> None:
        """Another map: the ids mean other monsters here."""
        self.frozen.clear()

    # ---------------------------------------------------------------- the pick
    def room(self, v: View) -> Skill | None:
        """Two or more monsters striking at us and a channel to protect: the freezing area skill
        round us (Frost Nova), when it reaches every one of them. Frozen, they can't break the
        channels that follow (ROOM_ATTACKERS). It goes off round us, so how far the target stands
        says nothing (SkillBook.ring_press). Not with a boss among them: bosses ignore control
        skills (the game's own rules), so it would stay free to strike."""
        if not self._channel_to_protect(v):
            return None
        att = self.book.swinging(v.now)
        if len(att) < ROOM_ATTACKERS:
            return None
        where = {e["id"]: e for e in v.foes}
        if not all(i in where for i in att):
            return None
        from . import bosses
        if any(bosses.is_boss(where[i]) for i in att):
            return None
        far = max(math.hypot(where[i]["x"] - v.me["x"], where[i]["y"] - v.me["y"]) for i in att)
        rooms = [s for s in v.skills if s.get("role") == "aoe" and "freeze" in (s.get("effects") or ())
                 and not s.get("cast") and far <= float(s.get("range") or 0) - 0.5]
        choice = max(rooms, key=lambda s: (s["page"] == v.up, v.score(s)), default=None)
        if choice is not None:
            self.book.ring_press = choice["name"]
        return choice

    def _channel_to_protect(self, v: View) -> bool:
        """A channel of ours the bot would start if no monster swung at us. Looked for on the keys,
        not among the pick's skills: the swings that call for room have taken it out of those."""
        book = self.book
        if book.on_the_move:
            return False          # no channel goes on a walk
        from .combat import NEVER
        return any(x.get("cast") and x.get("role") not in NEVER and self._would_cast(x) and book.allowed(x)
                   and book.ready(x, v.now) and book.affordable(x, v.now) and v.in_range(x)
                   for page in book.pages(v.up) for x in book.slots.get(page, []))

    def _would_cast(self, x: Skill) -> bool:
        """The bot ever starts this channel: the player wants it whenever it is ready, or a combo puts
        it in place of the base attack (the arrow)."""
        combos = self.book.combos
        return x.get("use") == "ready" or (combos is not None
                                           and any(r["filler"] == x["name"] for r in combos.of("filler")))
