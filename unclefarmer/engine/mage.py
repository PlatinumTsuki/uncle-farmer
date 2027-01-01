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

# Ice Arrow against Magic Sphere: the same 4,000 attack, plus an Ice Spike (up to 5), each worth 20% more
# Ice Lance. Not measured: whether its 1.5 s channel comes on top of the global cooldown or runs inside
# it. On top, an arrow does about half a sphere's damage for its time, so it is kept to the one thing
# only it does: building a spike just before an Ice Lance.
ICE_LANCE = "Ice Lance"
ICE_ARROW = "Ice Arrow"
ICE_FINGER = "Ice Finger"   # a critical arrow, or one into an Aqua Jet, condenses the target (3x Ice Lance)
SPIKE_CAP = 5               # "up to 5"
PRESSED_FOR = 1.5           # seconds an Ice Lance pressed and not yet reported counts as on its way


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
        self.spikes_read = 0     # the Ice Spikes the T key last counted
        self.arrows = 0          # Ice Arrows of ours that hit since: each may have built one

    # ---------------------------------------------------------------- what the casts say
    def cast(self, info: Skill, hits: list[list[int]], t: float) -> None:
        """Our cast: a freezing one (Frost Nova) holds the monsters it struck until its time runs
        out; any other that hurt a frozen monster frees it ("dealing damage to the target will
        break its Frozen effect"). An arrow that hit may have built a spike."""
        struck = [h[0] for h in hits if h[0] < 0]
        if info.get("name") == ICE_ARROW and struck:
            self.arrows += 1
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
        return any(x.get("cast") and x.get("role") not in NEVER and self._would_cast(x, v.now) and book.allowed(x)
                   and book.ready(x, v.now) and book.affordable(x, v.now) and v.in_range(x)
                   for page in book.pages(v.up) for x in book.slots.get(page, []))

    def _would_cast(self, x: Skill, now: float) -> bool:
        """The bot would start this channel next: the player wants it whenever it is ready, or a combo
        puts it in place of the base attack (the arrow) and it would follow the freeze at once."""
        if x.get("use") == "ready":
            return True
        combos = self.book.combos
        return (combos is not None and any(r["filler"] == x["name"] for r in combos.of("filler"))
                and self._arrow_of_use(now) and self._arrow_follows(x, now))

    def _arrow_follows(self, x: Skill, now: float) -> bool:
        """The arrow goes right after the freeze's global cooldown: Ice Lance not ready then (it would go
        first) but ready once the arrow and its global cooldown are over, as filler_worth asks."""
        gcd = self.book.gcd()
        after = now + gcd
        return not self._lance_by(after) and self._lance_by(after + float(x.get("cast") or 0) + gcd)

    # ---------------------------------------------------------------- the arrow
    def filler_worth(self, s: Skill, now: float) -> bool:
        """The arrow in place of a Magic Sphere now (combos: filler): only of use (_arrow_of_use), and
        with Ice Lance ready once the arrow and its global cooldown are over, so the spike is spent."""
        if s["name"] != ICE_ARROW:
            return True
        pressed = self.book.pending.get(ICE_LANCE)
        if pressed is not None and now - pressed < PRESSED_FOR:
            return False          # the Lance is on its way: its cooldown is about to start
        return self._arrow_of_use(now) and self._lance_by(now + float(s.get("cast") or 0) + self.book.gcd())

    def _lance_by(self, at: float) -> bool:
        """Ice Lance can go by then, as far as we know: its cooldown over, not left out past then after
        the game refused it (SkillBook.refuse), and our MP, as last read, pays for it."""
        x = self.book.skill(ICE_LANCE)
        refused: dict[str, float] = getattr(self.book, "refused", {})
        if x is None or not self.book.ready_by(ICE_LANCE, at) or refused.get(ICE_LANCE, 0.0) > at:
            return False
        magic: tuple[float, float] | None = getattr(self.book.b, "heal_magic", None)
        return magic is None or magic[0] >= float(x.get("mana") or 0)

    def _arrow_of_use(self, now: float) -> bool:
        """Never without an Ice Lance the bot may cast, nor at five spikes (the T key), unless Ice
        Finger makes an arrow condense the target too."""
        return self._lance() and (ICE_FINGER in self.book.talents or (self._spikes(now) or 0) < SPIKE_CAP)

    def _lance(self) -> bool:
        """Ice Lance is on a key the bot can press and may use in an ordinary fight."""
        book = self.book
        return any(x["name"] == ICE_LANCE and x.get("use") not in ("never", "emergency")
                   for page in book.pages(book.page()) for x in book.slots.get(page, []))

    def _spikes(self, now: float) -> int | None:
        """The Ice Spikes we hold, as the T key last said; None without a fresh reading."""
        return self.book.points(now)

    def read(self, n: int) -> None:
        """A new answer of the T key: the spikes we hold."""
        self.spikes_read, self.arrows = n, 0

    def reads_spikes(self) -> bool:
        """The T key is worth pressing: the bot may put the arrow in, and enough arrows have hit since the
        last count to have built all five (the game reads each answer out, so not before). Never with
        Ice Finger, where an arrow is of use at five too."""
        return (self.spikes_read + self.arrows >= SPIKE_CAP and ICE_FINGER not in self.book.talents
                and self._lance() and self.book.skill(ICE_ARROW) is not None)
