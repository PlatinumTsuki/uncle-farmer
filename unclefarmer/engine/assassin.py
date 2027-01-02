"""The Assassin's way of fighting, from the game's skill and talent texts and a player's logs.

Kidney Strike and Leap Gouge ("Increase 100% Critical Hit for 10 seconds", 30 s cooldown shared)
and Piercing Shriek (+50% critical hit for every ally, the Assassin too, 2 minutes, 20 combos)
multiply the character's own critical hit stat: they never make every hit critical (that would
let Relentless Slash, which "recover[s] 8 combos on critical hits", loop for ever). An Assassin's
log bore it out: 41-42% critical hits on every day before, 50% the day the bot opened 288 such
windows, and Relentless Slash crit 49% of the time inside them.

So Relentless Slash is never free: at half the hits critical it costs about 4 combos for some
35,000 (its +30% a cast builds up); Rapid Sting ("0-8 combos", 6 s cooldown) takes what there is up to 8
and hit about as hard with 3 as with 8 (tried in game, 2026-12-10: 26,100 with 3, 27,500-29,800 with 4-6, a
night's median 30,600 with 8 or more; Blade Strike 16,800 for none), the best use of a combo by far, so it
goes whenever it is up with 3 or more: combos come back by themselves, about one a second (measured in
game, out of a fight too), and a full bar wastes them; Blade
Fury Dance hit 110,000-280,000 a cast on a pack; Fan of Knives costs no combos at all.

The order (pick), after the player's own "whenever ready" skills:
  1. Kidney Strike with KIDNEY_COMBOS to spend while its critical hits last, unless the target
     dies before it pays and no other monster is there to take the rest;
  2. a long fight: Puncture and Slit Throat when they are not on the target;
  3. three or more monsters round us: Blade Fury Dance; two or more in its arc: Fan of Knives;
  4. Rapid Sting when it can go (up, and 3 combos there or no T-key reading), else
     Relentless Slash: no combos are kept back for Relentless Slash.
Then the usual picker (Blade Strike).

Combos are saved for Shriek only for HOLD_MOST seconds in a row: if the bar never gets to 20 (a
smaller bar, combos that go with each monster - nothing in the texts says how they come), the bot
spends for HOLD_REST seconds and then tries again, instead of pressing Blade Strike for ever. A full
bar is always spent.

Leap Gouge opens the fight from 15-20 yards when nothing is hitting us (a hit breaks a channel) and
there are combos for its critical hits; nearer, walking up and Kidney Strike do as well (the same
cooldown). Shadow Steps (+50% speed) starts a walk to a monster more than 12 yards off (speed_to).

The combos at hand a skill needs (least), what a cast took of them (as_spent) and what the field log
says of each cast (field_notes) are here too; the skill book, the fight and the walk only ask Play at
fixed points.

Every cast goes to the field log with its critical hits and the combos before it (combat.py), so a
player's log can settle what is still guessed. A level 89 Assassin's night (2026-12-09) settled two: the +30%
of Relentless Slash lasts under 5 s (RELENTLESS_KEEP), and combos come back by themselves, about one a
second; game tests the next night, what Rapid Sting does with fewer than 8."""

from __future__ import annotations

import math
from collections.abc import Collection
from typing import TYPE_CHECKING, Any, Protocol

from ..i18n import _

if TYPE_CHECKING:
    from .bot import Bot
    from .combat import SkillBook

Skill = dict[str, Any]


class View(Protocol):
    """What a pick sees (combat._PickView)."""

    skills: list[Skill]
    target: dict[str, Any]
    big: bool
    pack: int

    def in_range(self, s: Skill) -> bool: ...
    def running(self, s: Skill) -> bool: ...
    def area_hits(self, s: Skill) -> int: ...


ASSASSIN = "Assassin"
KIDNEY = "Kidney Strike"
LEAP_GOUGE = "Leap Gouge"
RELENTLESS = "Relentless Slash"
RAPID = "Rapid Sting"
SHRIEK = "Piercing Shriek"
FURY = "Blade Fury Dance"
KNIVES = "Fan of Knives"
PUNCTURE = "Puncture"
SLIT = "Slit Throat"
DETERMINATION = "Assassin's Determination"   # "Increase Maximum Combo by 2"
SEAL_FATE = "Seal Fate"                      # "each critical hit gives you 1 additional combo"

CRIT_WINDOW = 10.0       # seconds of doubled critical hit after Kidney Strike or Leap Gouge
RELENTLESS_KEEP = 4.0    # seconds Relentless Slash's +30% waits for the next one: measured, a normal hit 5 s or more after
                         # the last one did ~20,000 as a first one, under 5 s ~26,400 (a level 89's night, 2026-12-09)
RELENTLESS_MOST = 4      # "stacks 4 times at max"
COMBO_MOST = 20          # the combo bar (22 with Assassin's Determination)
KIDNEY_COMBOS = 3        # combos at hand for a critical window to be worth opening: Rapid Sting's least. About 10
                         # more come back by themselves during its 10 s (measured), and with Rapid Sting from 3 the
                         # bar seldom gets to 8 (the 8 before would have left the window shut nearly always)
KIDNEY_HP = 25           # % HP under which a lone monster dies before the window pays
KNIVES_HITS = 2          # monsters in Fan of Knives' arc for it to beat a single hit
FURY_HITS = 3            # monsters round us for Blade Fury Dance (110,000-280,000 a cast on a pack)
HOLD_MOST = 20.0         # seconds in a row combos are saved for Piercing Shriek...
HOLD_REST = 20.0         # ... then spent this long before saving again
LEAP_FROM = 15.0         # yards: nearer, walking up and Kidney Strike open the same critical hits
SPEED_FROM = 12.0        # yards: a walk to a monster this far starts with Shadow Steps


def gouge_skill(x: Skill) -> bool:
    """A channelled teleport to the target (Leap Gouge): a leap too, but a hit breaks it."""
    return (x.get("role") == "engage" and bool(x.get("cast"))
            and "teleport to the target" in x.get("text", "").lower())


class Play:
    """One Assassin's fight state: the critical window, Relentless Slash's streak, combos kept."""

    def __init__(self, book: SkillBook, talents: Collection[str]) -> None:
        self.book = book
        self.set_talents(talents)
        self.crit_until = 0.0
        self.streak = 0
        self.streak_at = -1e9
        self.hold_since: float | None = None   # when the saving for Shriek began (None: not saving)
        self.spend_until = 0.0                 # saved too long: spend until then
        self.told: set[str] = set()            # lines said once a run

    def set_talents(self, talents: Collection[str]) -> None:
        """What the activated talents change: the size of the combo bar, Seal Fate's extra combo."""
        self.most = COMBO_MOST + (2 if DETERMINATION in talents else 0)
        self.seal_fate = SEAL_FATE in talents

    # ---------------------------------------------------------------- what the game told us
    def cast(self, name: str, t: float, crit: bool) -> None:
        """One of our casts, confirmed by the game (t: when)."""
        if name in (KIDNEY, LEAP_GOUGE):
            self.crit_until = t + CRIT_WINDOW
            if "window" not in self.told:
                self.tell("window", _("{skill}: critical hits doubled for {seconds} s", skill=name,
                                      seconds=int(CRIT_WINDOW)))
        if name == RELENTLESS:
            self.streak = min(RELENTLESS_MOST, self.streaking(t) + 1)
            self.streak_at = t
        if name == SHRIEK:
            self.hold_since = None

    def combos_after(self, name: str, crit: bool, spent: int) -> int:
        """What a confirmed cast did to our combos: -spent, unless Relentless Slash crit (its 8
        come back), plus Seal Fate's one for a critical hit."""
        delta = 0 if (name == RELENTLESS and crit) else -spent
        return delta + (1 if crit and self.seal_fate else 0)

    def as_spent(self, name: str, info: Skill, t: float) -> Skill:
        """A cast as it really spent: a "0-20 combos" skill (classplay combo_least) that went with fewer
        took what there was, not its 20, so the combos left (and Shadow of Erosion) go by what it took.
        The skill's own record when no reading from before the cast says what there was."""
        before = self.book.points(t) if t > self.book.pts_at else None
        if before is None or not info.get("combo_cost") or name not in self.book.class_play.combo_least:
            return info
        return dict(info, combo_cost=min(int(info["combo_cost"]), before))

    def field_notes(self, t: float) -> dict[str, object]:
        """What the field log adds to each of our casts: whether the critical window and Piercing Shriek
        were on, and how many Relentless Slashes in a row."""
        return {"boost": self.in_window(t), "shriek": self.shriek_up(t), "streak": self.streaking(t)}

    def in_window(self, now: float) -> bool:
        return now < self.crit_until

    def streaking(self, now: float) -> int:
        """Relentless Slash's stacks still waiting for the next one."""
        return self.streak if now - self.streak_at <= RELENTLESS_KEEP else 0

    def window_pays(self, now: float) -> bool:
        """There are combos to spend in a critical window opened now (Kidney Strike, Leap Gouge).
        Without the T key: yes; with it but no fresh reading yet (a fight's start): not yet."""
        points = self.book.points(now)
        if points is None:
            return not self.book.b.p.get("points_key")
        return points >= KIDNEY_COMBOS

    def least(self, name: str, need: int) -> int:
        """The combos the skill name needs: the fewest the game takes a "0-20 combos" skill with
        (classplay combo_least, tried in game), else need, skills.json's most."""
        return min(need, self.book.class_play.combo_least.get(name, need))

    # ---------------------------------------------------------------- getting to a monster
    def gouges(self, dist: float, now: float) -> list[Skill]:
        """The ready Leap Gouge that may open on a monster `dist` yards off: from LEAP_FROM on (nearer,
        walking up and Kidney Strike do as well), while standing, with combos for its critical hits,
        and nothing striking at us (a hit breaks its channel). None of them otherwise."""
        from .combat import LEAP_MARGIN
        book = self.book
        if dist < LEAP_FROM or book.on_the_move:
            return []
        found = [dict(x, page=pg) for pg, row in book.slots.items() for x in row
                 if gouge_skill(x) and book.allowed(x) and float(x.get("range") or 0) - LEAP_MARGIN >= dist
                 and book.ready(x, now) and book.affordable(x, now)]
        # (who strikes at us: read only for a gouge that is up)
        return found if found and self.window_pays(now) and book.calm(now) else []

    def speed_to(self, bot: Bot, mob: dict[str, Any]) -> None:
        """A walk to a monster more than SPEED_FROM yards off starts with Shadow Steps (+50% movement
        speed) when it is up. Not on a fusion beast, not with a menu open, not when walking only
        (walk_only)."""
        sb = self.book
        if not sb.ok or bot.walk_only:
            return
        me = bot.me()
        if math.hypot(mob["x"] - me["x"], mob["y"] - me["y"]) < SPEED_FROM:
            return
        now = bot.clock.time()
        if not any(sb.speed_skill(x) and sb.ready(x, now) for row in sb.slots.values() for x in row):
            return                # nothing ready: no need to ask the game about beasts
        from . import beasts
        if any(r.get("active") for r in beasts.owned(bot)):
            return
        press = sb.speed_now(now)
        if press and not bot.dialog().get("open"):
            bot.log(_("{skill} to reach {name}", skill=press[1], name=mob["name"]))
            bot.key(press[0])
            sb.hear_press(press[1])     # (a silent one: Shadow Steps)

    # ---------------------------------------------------------------- combos kept for Shriek
    def shriek(self) -> Skill | None:
        """Piercing Shriek on our keys, when the bot may keep it up."""
        b = self.book.b
        if not b.p.get("use_buffs", True):
            return None
        if getattr(b, "following", None) and not getattr(b, "follow_buffs", False):
            return None              # following someone: buffs wait for their word (buff_now)
        x = self.book.skill(SHRIEK)
        return x if x is not None and self.book.allowed(x) else None

    def shriek_up(self, now: float) -> bool:
        x = self.book.skill(SHRIEK)
        return x is not None and now - self.book.used.get(SHRIEK, -1e9) < (self.book.duration(x) or 120.0) - 3

    def keeping(self, now: float) -> bool:
        """Combos are being saved for Piercing Shriek: it is on our keys, it isn't up, and the game
        hasn't just turned it down; not with a full bar, not for more than HOLD_MOST seconds in a
        row. Only with a fresh T-key reading (without one nothing is kept)."""
        points = self.book.points(now)
        if self.shriek() is None or points is None or self.shriek_up(now) or points >= self.most:
            self.hold_since = None
            return False
        sb = self.book
        tried = sb.buff_tried.get(SHRIEK, -1e9)
        from .combat import BUFF_RETRY
        if tried > sb.used.get(SHRIEK, -1e9) + 0.5 and now - tried < BUFF_RETRY:
            return False             # pressed and not cast (too few combos after all): spend meanwhile
        if now < self.spend_until:
            return False
        if self.hold_since is None:
            self.hold_since = now
        elif now - self.hold_since > HOLD_MOST:
            self.hold_since, self.spend_until = None, now + HOLD_REST
            return False
        return True

    def holds(self, x: Skill, now: float) -> bool:
        """This combo spender waits: the combos go to Piercing Shriek first. Relentless Slash too:
        no window makes every hit critical, so it costs combos there as anywhere."""
        if x["name"] == SHRIEK or not x.get("combo_cost"):
            return False
        return self.keeping(now)

    # ---------------------------------------------------------------- choosing
    def pick(self, v: View, now: float) -> Skill | None:
        """The skill the Assassin's order wants now, from v.skills (ready, affordable, allowed), or None."""
        have = {s["name"]: s for s in v.skills if v.in_range(s)}
        kidney = have.get(KIDNEY)
        if kidney is not None and not self.in_window(now) and self.window_pays(now) and self._lasts(v):
            return kidney
        if v.big:
            for name in (PUNCTURE, SLIT):
                if name in have and not v.running(have[name]):
                    return have[name]
        fury = have.get(FURY)
        if fury is not None and v.area_hits(fury) >= FURY_HITS:
            return fury
        knives = have.get(KNIVES)
        if knives is not None and v.area_hits(knives) >= KNIVES_HITS:
            return knives
        # Rapid Sting whenever it can go (in `have`: up, 3 there - classplay's combo_least): combos come back by themselves
        # (~1 a second, measured) and the bar was full in a quarter of a night's readings, so keeping 8 more
        # for Relentless Slash (16, before) only lost them
        return have.get(RAPID) or have.get(RELENTLESS)

    @staticmethod
    def _lasts(v: View) -> bool:
        """A window opened on this target pays: it lasts long enough, or another monster is there
        to take the rest of the window (it is on us, not on the monster)."""
        t = v.target
        most = t.get("maxhp") or t.get("hp") or 0
        return v.big or v.pack > 1 or not most or 100.0 * (t.get("hp") or 0) / most >= KIDNEY_HP

    def tell(self, what: str, line: str) -> None:
        """A line for the log, once a run."""
        if what in self.told:
            return
        self.told.add(what)
        self.book.b.log(line)
