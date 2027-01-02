"""The Mage's ice: its combos, the monsters its freeze holds still, Frost Nova to make room for a
channel, its Ice Spikes, its Ice Shield and the Ice Arrow it opens with. The Mage's class profile
(classplay) attaches it to the skill book, and everything here is the Mage's alone. What serves every
class stays in combat.py: the choice by damage, and holding back a channel a monster's next swing
would break (SkillBook.channel_safe), which for the Mage asks the shield here."""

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

# Ice Arrow against Magic Sphere, measured live 2027-01-01 (a level 100 Mage): the arrow's 1.5 s channel
# comes before the 1.5 s global cooldown, so an arrow costs about 3.1 s and a sphere about 1.55 s; on a
# monster nothing had touched the arrow hit about 77,000, the sphere 47,000, Ice Lance without a spike
# 42,000 to 46,000. A spike stays until an Ice Lance uses it up; a broken arrow does nothing. With a
# spike worth 20% of a lance (the text), a sphere still does a little more for its time than an arrow,
# so in the middle of a fight the arrow goes only just before Ice Lance. It also opens a fight, on a
# monster nothing has touched, far off, with nothing striking us (the player's choice).
ICE_LANCE = "Ice Lance"
ICE_ARROW = "Ice Arrow"
ICE_SHIELD = "Ice Shield"
BLIZZARD = "Blizzard"
AQUA_JET = "Aqua Jet"
ICE_FINGER = "Ice Finger"   # a critical arrow, or one into an Aqua Jet, condenses the target (3x Ice Lance)
SPIKE_CAP = 5               # "up to 5"
PRESSED_FOR = 1.5           # seconds an Ice Lance pressed and not yet reported counts as on its way
CHANNEL_SLACK = 0.3         # the arrow's report comes this long, at most, after its channel ends
OPEN_FROM = 6.0             # tiles: a monster at least this far away opens with an arrow
TOUCHED_FOR = 30.0          # a monster a cast of ours landed on this lately is not opened on again
# when a text gives no time
SHIELD_TIME = 30.0          # Ice Shield "lasts for 30 seconds"
RAIN_TIME = 8.0             # Blizzard: "frost damage for 8 seconds"
JET_TIME = 6.0              # Aqua Jet: "frost damage for 6 seconds" (a hit every 2 s)


class View(Protocol):
    """What the ice sees of one pick (combat._PickView)."""

    skills: list[Skill]
    me: dict[str, Any]
    foes: list[dict[str, Any]]
    target: dict[str, Any]
    dist: float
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
        self.shield_until = 0.0  # our Ice Shield, seen cast, lasts till then unless used up (shielded)
        self.shield_hp: float | None = None    # ... and our HP at the last look since
        self.rain_until = 0.0    # our Blizzard falls till then, breaking the freeze of what it hurts
        self.arrow_hp: float | None = None     # our HP as the last Ice Arrow was pressed
        self.broken_at: float | None = None    # when the arrow a blow broke was pressed

    # ---------------------------------------------------------------- what the casts say
    def cast(self, info: Skill, hits: list[list[int]], t: float) -> None:
        """Our cast, reported or heard. Ice Shield is on us; an Ice Lance used up our spikes; an arrow
        that hit may have built one. A freezing one (Frost Nova) holds the monsters it struck until its
        time runs out, but not one our Aqua Jet or Blizzard goes on hurting; any other that hurt a
        frozen monster frees it ("dealing damage to the target will break its Frozen effect")."""
        name = info.get("name")
        struck = [h[0] for h in hits if h[0] < 0]
        if name == ICE_SHIELD:
            self.shield_until = t + (self.book.duration(info) or SHIELD_TIME)
            self.shield_hp = self.book.our_hp()
        elif name == ICE_LANCE:
            self.spikes_read = self.arrows = 0
        elif name == ICE_ARROW and struck:
            self.arrows += 1
        elif name == BLIZZARD:
            self._rain(info, t)
        if "freeze" in (info.get("effects") or ()):
            for mid in struck:
                if not self._hurting(mid, t):
                    self.frozen[mid] = t + (self.book.duration(info) or FREEZE_TIME)
            return
        for mid in struck:
            self.frozen.pop(mid, None)

    def on_trust(self, name: str, t: float) -> None:
        """A press taken as cast, as its sound can't be heard: a Blizzard falls all the same. The shield
        is not taken to be on us so: nothing saw it go up."""
        if name == BLIZZARD:
            self._rain(self.book.skill(BLIZZARD) or {}, t)

    def _rain(self, info: Skill, t: float) -> None:
        self.rain_until = t + (self.book.duration(info) or RAIN_TIME)
        self.frozen.clear()

    def _hurting(self, mid: int, t: float) -> bool:
        """A damage of ours goes on at this monster: a freeze wouldn't hold it."""
        jet = self.book.landed.get((AQUA_JET, mid))
        return t < self.rain_until or (jet is not None and t - jet < JET_TIME)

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
        """Another map: the ids mean other monsters here, and a shield raised before is not counted on."""
        self.frozen.clear()
        self.shield_until = self.rain_until = 0.0

    # ---------------------------------------------------------------- the shield
    def shielded(self, now: float, lasting: float = 0.0) -> bool:
        """Our Ice Shield can be taken to be on us for `lasting` seconds from now, so no hit breaks a
        channel ("as long as the shield exists, you won't be interrupted by damage"): seen cast (its
        sound), not older than its time, and our HP lower at no look since. It takes the damage until
        it is used up: a loss of HP says it is gone."""
        if now >= self.shield_until:
            return False
        hp = self.book.our_hp()
        if hp is not None:
            if self.shield_hp is not None and hp < self.shield_hp:
                self.shield_until = 0.0
                return False
            self.shield_hp = hp
        return now + lasting <= self.shield_until

    # ---------------------------------------------------------------- the arrow's channel
    def on_press(self, name: str) -> None:
        """Our HP as an arrow is pressed: a loss of it since says a blow broke its channel."""
        if name == ICE_ARROW:
            self.arrow_hp, self.broken_at = self.book.our_hp(), None

    def _arrow_hurt(self, now: float) -> bool:
        """Our HP has gone down since the arrow was pressed, with no shield to take the blow: its channel
        is over and did nothing (measured: no damage, no spike, and the game says nothing)."""
        if self.shielded(now):
            return False
        hp = self.book.our_hp()
        return hp is not None and self.arrow_hp is not None and hp < self.arrow_hp

    def struck(self, name: str, now: float) -> bool:
        """A blow has come since our arrow was pressed, no shield of ours taking it (a swing at us, a
        dodged one too, or HP gone): it isn't pressed again, as that press would start a channel under
        the blows."""
        sent = self.book.pending.get(name) if name == ICE_ARROW else None
        if sent is None or self.shielded(now):
            return False
        return self._arrow_hurt(now) or any(seen[-1] > sent for seen in self.book.swings.values() if seen)

    def channel_left(self, now: float) -> float:
        """Seconds until a pressed arrow still unreported has surely ended its channel: another press
        before that would cut it short or be refused. 0 once a blow has broken it."""
        sent = self.book.pending.get(ICE_ARROW)
        if sent is None or sent == self.broken_at:
            return 0.0
        x = self.book.skill(ICE_ARROW) or {}
        left = sent + float(x.get("cast") or 0) + CHANNEL_SLACK - now
        if left <= 0:
            return 0.0
        if self._arrow_hurt(now):         # (our HP is read only while the channel may still run)
            self.broken_at = sent
            return 0.0
        return left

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
        if len(att) < ROOM_ATTACKERS or any(self._hurting(i, v.now) for i in att):
            return None           # (our Blizzard or Aqua Jet would break its freeze at once)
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
        """A channel of ours the bot would start if no monster swung at us, and that no shield of ours
        protects already. Looked for on the keys, not among the pick's skills: the swings that call for
        room have taken it out of those."""
        book = self.book
        if book.on_the_move:
            return False          # no channel goes on a walk
        from .combat import NEVER
        return any(x.get("cast") and x.get("role") not in NEVER and not self.shielded(v.now, float(x["cast"]))
                   and self._would_cast(x, v.now) and book.allowed(x) and book.ready(x, v.now)
                   and book.affordable(x, v.now) and v.in_range(x)
                   for page in book.pages(v.up) for x in book.slots.get(page, []))

    def _would_cast(self, x: Skill, now: float) -> bool:
        """The bot would start this channel next: the player wants it whenever it is ready, or a combo
        puts it in place of the base attack (the arrow) and it would follow the freeze at once."""
        if x.get("use") == "ready":
            return True
        combos = self.book.combos
        return (combos is not None and any(r["filler"] == x["name"] for r in combos.of("filler"))
                and self._arrow_of_use() and self._arrow_follows(x, now))

    def _arrow_follows(self, x: Skill, now: float) -> bool:
        """The arrow goes right after the freeze's global cooldown: Ice Lance not ready then (it would go
        first) but ready once the arrow and its global cooldown are over, as filler_worth asks."""
        gcd = self.book.gcd()
        after = now + gcd
        return not self._lance_by(after) and self._lance_by(after + float(x.get("cast") or 0) + gcd)

    # ---------------------------------------------------------------- the arrow
    def opener(self, choice: Skill | None, v: View) -> Skill | None:
        """On a monster nothing has touched, far off, with nothing striking us, Ice Arrow goes in place
        of the Magic Sphere or the Ice Lance the pick chose; Ice Lance follows it. An area skill for a
        pack or a long fight's debuff stays."""
        if choice is None or not (choice.get("role") == "base_attack" or choice.get("name") == ICE_LANCE):
            return choice
        arrow = next((s for s in v.skills if s["name"] == ICE_ARROW and v.in_range(s)), None)
        return arrow if arrow is not None and self._opens(arrow, v) else choice

    def _opens(self, arrow: Skill, v: View) -> bool:
        hp, top, mid = v.target.get("hp"), v.target.get("maxhp"), v.target.get("id")
        if not top or hp is None or hp < top or v.dist < OPEN_FROM or not self.book.calm(v.now):
            return False
        if isinstance(mid, int) and self._touched(mid, v.now):
            return False
        if self._spikes() >= SPIKE_CAP and self._lance_by(v.now):
            return False          # five spikes: the Lance first, which uses them
        magic: tuple[float, float] | None = getattr(self.book.b, "heal_magic", None)
        return self._arrow_of_use() and (magic is None or magic[0] >= float(arrow.get("mana") or 0))

    def _touched(self, mid: int, now: float) -> bool:
        """A cast of ours landed on this monster lately, and not on a dead one that had its id."""
        died = self.book.downed.get(mid, -math.inf)
        return any(target == mid and when > died and now - when < TOUCHED_FOR
                   for (_name, target), when in self.book.landed.items())

    def filler_worth(self, s: Skill, now: float) -> bool:
        """The arrow in place of a Magic Sphere now (combos: filler): only of use (_arrow_of_use), and
        with Ice Lance ready once the arrow and its global cooldown are over, so the spike is spent."""
        if s["name"] != ICE_ARROW:
            return True
        pressed = self.book.pending.get(ICE_LANCE)
        if pressed is not None and now - pressed < PRESSED_FOR:
            return False          # the Lance is on its way: its cooldown is about to start
        return self._arrow_of_use() and self._lance_by(now + float(s.get("cast") or 0) + self.book.gcd())

    def _lance_by(self, at: float) -> bool:
        """Ice Lance can go by then, as far as we know: its cooldown over, not left out past then after
        the game refused it (SkillBook.refuse), and our MP, as last read, pays for it."""
        x = self.book.skill(ICE_LANCE)
        refused: dict[str, float] = getattr(self.book, "refused", {})
        if x is None or not self.book.ready_by(ICE_LANCE, at) or refused.get(ICE_LANCE, 0.0) > at:
            return False
        magic: tuple[float, float] | None = getattr(self.book.b, "heal_magic", None)
        return magic is None or magic[0] >= float(x.get("mana") or 0)

    def _arrow_of_use(self) -> bool:
        """Never without an Ice Lance the bot may cast, nor at five spikes, unless Ice Finger makes an
        arrow condense the target too."""
        return self._lance() and (ICE_FINGER in self.book.talents or self._spikes() < SPIKE_CAP)

    def _lance(self) -> bool:
        """Ice Lance is on a key the bot can press and may use in an ordinary fight."""
        book = self.book
        return any(x["name"] == ICE_LANCE and x.get("use") not in ("never", "emergency")
                   for page in book.pages(book.page()) for x in book.slots.get(page, []))

    def _spikes(self) -> int:
        """The Ice Spikes we hold, as far as we know: what the T key last counted and the arrows that
        hit since, none after an Ice Lance (they never run out by themselves)."""
        return min(SPIKE_CAP, self.spikes_read + self.arrows)

    def read(self, n: int) -> None:
        """A new answer of the T key: the spikes we hold."""
        self.spikes_read, self.arrows = n, 0

    def reads_spikes(self) -> bool:
        """The T key is worth pressing: the bot may put the arrow in, and enough arrows have hit since the
        last count to have built all five (the game reads each answer out, so not before). Never with
        Ice Finger, where an arrow is of use at five too."""
        return (self.spikes_read + self.arrows >= SPIKE_CAP and ICE_FINGER not in self.book.talents
                and self._lance() and self.book.skill(ICE_ARROW) is not None)
