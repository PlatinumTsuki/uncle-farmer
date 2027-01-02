"""Picking the skill to press, from what the game says about the character's own skills.

Sources, all the game's own:
  - `mem skills` (agent v6+): the learned combat skills and which attack key holds which skill
    (world.ak: key index 1-10 = page one, 11-20 = page two, Caps Lock flips the page).
  - `mem ui` attack_page (agent v7+): which page is up now (Win.y; 0 = keys 1-10).
  - data/skills.json (from the game's skill texts and help pages): each
    skill's class, role, range, cooldown, targets and the condition that makes it worth pressing.
  - config/input.ini: which keyboard key each attack slot is (W_ATTACK1..10).

The client keeps no cooldowns for combat skills, so we time them from our own presses with the
cooldown in the skill text. Pressing a skill that isn't ready only costs one key press.

Rules (help pages, 2 Basic Rules of the Game): bosses and city guards ignore control skills;
same-kind buffs replace each other; repeated control of one type makes the target immune for 15 s.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, TYPE_CHECKING, cast
import functools
import math
import re

from .. import applog, atlas, datafile, gamekeys, jsonio as json, sounds
from ..link import AgentError
from ..clock import clock_for
from ..i18n import _
from . import assassin, classplay, mage
from . import combos as combo_rules
from . import elf_combos

if TYPE_CHECKING:
    from .botparts.parts import Parts

# A skill: its record from data/skills.json (name, role, range, cd, text...) with the key it sits on
# ("key", "still", "slot", "page") and the player's choice for it ("use").
Skill = dict[str, Any]
Press = tuple[str, str]          # (key, skill name) to press

# Marks a key of the second skill page that is pressed as its own slot (11-20), with no page turn
# ("page2+j", "alt+page2+j": SkillBook.by_slot, agent 92). The keyboard never gets it (keys.keyboard_key).
PAGE_TWO = "page2+"

DEFAULT_KEYS = gamekeys.ATTACK_DEFAULTS
PACK_RADIUS = 8.0        # monsters this close to the target count as one pack
# What an area skill hits, by the shape its own text gives (every class's, data/skills.json):
#   an arc in front, aimed at the target: "4 targets within 20 yards and 90 degrees" (Multi Shot,
#     Ice Storm, Ice Orb, Icicle, Fire Surge, Blazing Storm, Holy Light Wave, Fan of Knives);
#   straight ahead: "3 enemies within 5 yards ahead" (Sweep Attack, Flesh Cleave, Rampage Hack),
#     counted as a 90-degree arc;
#   a ring round us: "4 enemies within a 5-yard radius" (Whirlwind Slash, Blade Fury Dance, Frost
#     Nova, Divine Nova "around you", Dead Toxin spreading out on the ground);
#   an area where it lands, round the target: Blizzard ("in an area of 10-yard radius"), Skeleton
#     Explosion ("additional targets within an 8-yard radius").
# Counted only round the target, the arcs were under-counted: the Hunter's Multi Shot went off 37
# times in a 15-minute Scorpion Cave (one-hit kills) where ~150 were possible.
CONE = re.compile(r"within (\d+(?:\.\d+)?) yards and (\d+) degrees", re.I)
AHEAD = re.compile(r"(\d+(?:\.\d+)?) yards ahead", re.I)
RADIUS = re.compile(r"(\d+(?:\.\d+)?)-yard radius", re.I)
AT_TARGET = re.compile(r"in an area of|on contact|additional targets", re.I)
ADDITIONAL = re.compile(r"up to (\d+) additional targets", re.I)   # Skeleton Explosion: 1 + 5
AHEAD_DEGREES = 90.0     # "yards ahead": the arc a melee sweep covers
CONE_SLACK = 5.0         # degrees past the arc's edge still counted: positions are a step behind
LEAD = 0.1               # press this much before the cooldown ends: the press still travels to the server
RETRY = 0.3              # a press the game didn't cast (sent too early, lost) is pressed again this soon
PENDING_CAST_WINDOW = 1.5 # seconds a skill waits for confirmation, plus its cast time
BURST_EARLY = 0.15       # with press_burst, start pressing this long before the cooldown should end
BURST_GAP = 0.05         # ... and press again this often until the game casts it
SLOT_GAP = 0.08          # the same through agent 45's `slot`: a key's 30 ms hold plus BURST_GAP, so the
                         # server gets no more cast requests (OUT op=15, one per press) than from keys
CHANNEL_RETRIES = 2        # a free channel no press of which cast is pressed again this often
FREE_MARGIN = 0.3          # ... and pressed for this much less than the global cooldown (free_burst_time)
BURST_MAX = 1.2          # ... for at most this long (out of range, no target: the cast never comes)
TRUST_MARGIN = 0.3       # a press taken as cast (unheard) goes on this long past the global cooldown's end...
TRUST_GCD = 1.5          # ... which, not yet measured, is taken as the longest seen (a Sorceress)
TRUST_RETRY = 5.0        # a shield taken as cast and never heard of may be raised again this long after, when it matters
LONG_BUFF = 60.0         # a buff lasting this long (or longer) is kept up all the time
UNDER_ATTACK = 4.0       # s: HP that fell this recently still counts as being under attack (emergency)
BUFF_RETRY = 20.0        # a buff press the game didn't cast (no rage, no combos yet) waits this long
SPEED_WALK_MIN = 25      # a walk on foot this many steps long or more starts with a speed skill (Wind Step)
LEAP_PAST_REACH = 1.0    # a leap to reach a monster (Leap Slash) only from this far past our own reach...
LEAP_MARGIN = 0.5        # ... and this far inside the leap's range: positions are a moment old
JUMP_BACK = 12.0         # tiles a jump backward (the Hunter's Escape) carries us, measured on 148 casts
TARGET_REACH = 20.0      # tiles: the game itself sends no targeted skill at a target farther than this
FREE_GUARD_BELOW = 90    # a free guard (Summon Spirit) goes up under attack once HP is below this %
POINTS_FRESH = 6.0       # a T-key reading (rage, marks, combos) older than this isn't trusted
BASE_RANGE = 20.0        # a ranged class's reach when no base attack on our keys gives one (Arcane Shot's)
REFUSED_WAIT = 3.0       # a skill the game wouldn't cast for a whole burst is left this long...
REFUSED_WAIT_RAGE = 8.0  # ... or this long when it spends rage or combos (they take several hits to build)
LONG_FIGHT_HP = 3.0      # a target with this many times our max HP is a long fight
HEAL_MP_PCT = 10.0       # % of max MP a heal skill whose cost the data doesn't give is taken to need
# Channels and monsters' swings (Phase 1b, measured 2026-11-15/17 on two Mage nights): a hit on us
# always breaks a channel, silently, and a monster swings at us on a fixed clock (median 2.02 s
# between one monster's hits). So a channel is started only when no monster that swung at us lately
# swings again before it ends. Replayed over 4,623 Ice Arrows: that keeps off 48% of the 1,597 that
# broke, and of the arrows it holds back 52% would have broken (the rule "no channel within T s of
# a hit" held back as many good ones as broken). For the Mage the arrow only stands in for Magic
# Sphere, the same 4,000 attack with no channel, so a held-back arrow costs only an Ice Spike.
# (A frozen monster doesn't swing: the Mage's ice says which are held, mage.py.)
SWING_GAP = 2.02         # a monster's swing gap until we have seen two of its swings at us
SWING_GAP_MIN = 0.5      # no monster swings faster than this (a misread pair of reports)
SWING_SEEN = 4.0         # a monster that last swung at us this long ago is no longer counted
SWING_KEPT = 6           # swings kept per monster (enough for a median gap)
# Escape as a kite (Phase 1b item 6, the Hunter's part): a monster on top of a ranged character that
# has struck lately, HP under KITE_BELOW, and Escape up: jump the 12 tiles away so it spends the next
# seconds walking instead of hitting. The game jumps us away from the TARGET, whatever way we face, and
# only with a target selected (seen in game 2026-12-09: three jumps, each straight away from the
# monster, one of them on a slant). Only when the line to the landing is walkable and the target is still
# within reach from there. Under 60% HP the old rule still jumps without those checks.
KITE_BELOW = 90          # % HP under which a monster on top is worth a jump
KITE_ON_TOP = 3.0        # tiles: a monster this close is on top of us
NEAR_SLACK = 0.5         # tiles past a trap's radius a monster still counts as in it: positions are a moment old
LOOK_FRESH = 1.0         # seconds the last pick's look stays good for a trap or an emergency control (pick is per press)
PREDICTED_FOR = 3.0      # seconds a press's count of monsters stays its cast's (a later cast is another press)
CHANNEL_START = 0.15     # a press now starts the channel about this much later (the press's trip)
# How close each class fights, and the melee classes whose "auto" attack style is the game's follow
# attack (the base attack walks us in): their class profiles (classplay.py).
MELEE = classplay.melee()
FOLLOWERS = classplay.followers()
# Skills the game casts without a cast report (classplay sounds) are confirmed by the sound the game
# plays for them (the run's connection listens for those ids: engine/listening.py), heard within this
# long of the press (a burst presses for BURST_MAX). Measured 2026-12-08 with castwatch.py and tests of
# the Priest's and the Sorceress's: the server's sound messages on a being (IN op=45) never carry them,
# and ours are played at no place (0, 0), another player's or a monster's at theirs.
SOUND_EARLY = 0.05       # a sound this much before our press time still counts (clocks a moment apart)
SOUND_PLACE = 1.0        # a sound played this far (tiles) or more from us is someone else's
SOUND_WINDOW = PENDING_CAST_WINDOW
SOUND_GIVE_UP = SOUND_WINDOW + 2.0   # no look for a press's sound after this (one read a moment late still finds it)
HEARD_WAIT = 0.4         # seconds waited after a silent press on a walk before its sound is read (it comes ~0.17 s after)
# How far inside its base attack's range a class fights: at the very edge a monster stepping back
# makes the cast "out of range". It was 2 tiles (a Hunter shot from 18 of its 20) and the player
# wants the class's own distance: half a tile is that, without the edge.
REACH_MARGIN = 0.5


def vitals_active(b: Any, now: float) -> bool:
    """May our HP and MP, and the pet's, be asked of the game now? Always, unless health_only_in_combat:
    then while fighting, under attack, or right after taking HP damage (HealthMixin._vitals_due and
    pets._pet_vitals_gate add the start and a few cases between fights). Potions and heals don't
    wait for it: they go by what was read already."""
    p: dict[str, Any] = getattr(b, "p", None) or {}
    if not p.get("health_only_in_combat", False):
        return True
    attackers_fn = getattr(b, "attackers", None)
    attacking = bool(attackers_fn()) if callable(attackers_fn) else False
    return (bool(getattr(b, "in_fight", False))
            or attacking
            or now < float(getattr(b, "_attack_vitals_until", -1e9)))


def buffs_between_fights(b: Any) -> bool:
    """May a long buff go up with no fight going on? Only where fights follow: on the farm (the farm
    loop is running, the dungeon farmed or held, a wait away from a boss) but not on its trips (the
    walk, a restock, a town stop), at a dungeon's door (dungeon.make_ready), or following a player
    whose `buff` message asked for them. Anywhere else - a tool or errand at an NPC, the end of a run,
    gathering, a script's talk or walk, town after a flight - a buff of minutes runs out before any
    fight and its cooldown (5 minutes for an aura) is gone when the farm needs it; the first fight
    anywhere still puts them up (pick passes the fight)."""
    if getattr(b, "following", None):
        return bool(getattr(b, "follow_buffs", False))
    if getattr(b, "readying_dungeon", False):
        return True
    if getattr(b, "farm_filter", None) is None:
        return False
    if getattr(b, "traveling", False) or getattr(b, "restocking", False):
        return False
    phases: list[list[Any]] = getattr(b, "_phases", None) or []
    return not any(frame and frame[0] == "town" for frame in phases)


def base_reach(skill_range: float) -> float:
    """The distance a class fights from, given its base attack's range: just inside it, and never
    under 4 (a melee class's 5 would otherwise put it on the monster's own tile)."""
    return max(4.0, float(skill_range) - REACH_MARGIN)


def book_reach(sb: SkillBook | None) -> float:
    """The reach our skill keys give: just inside the range of the class's base attack (base_reach),
    else 5."""
    if sb and sb.ok:
        base: list[float] = [x["range"] for pg in sb.slots.values() for x in pg
                             if x.get("role") == "base_attack" and x.get("range")]
        if base:
            return base_reach(min(base))
    return 5.0


@functools.lru_cache(maxsize=512)
def _shares_with(text: str) -> str | None:
    """The skill a text says it shares its cooldown with, or None."""
    m = re.search(r"share[sd]? CD with ([A-Z][\w' ]+?)(?:[,.;]|$)", text, re.I)
    return m.group(1).strip() if m else None


def _skill_named(name: str) -> Skill | None:
    """A skill of any class by its name (skills.json)."""
    return next((x for row in knowledge().values() for x in row if x["name"] == name), None)


_shared_cds: tuple[dict[str, list[Skill]], dict[str, float]] | None = None    # (the skills read, their groups)


def shared_cooldowns() -> dict[str, float]:
    """{cooldown group (SkillBook.cd_group): the longest cooldown among its skills}, for the groups of
    more than one skill. Worked out once for the skills.json that was read."""
    global _shared_cds
    know = knowledge()
    if _shared_cds is None or _shared_cds[0] is not know:
        groups: dict[str, dict[str, float]] = {}
        for row in know.values():
            for x in row:
                groups.setdefault(SkillBook.cd_group(x), {})[x["name"]] = float(x.get("cd") or 0.0)
        _shared_cds = know, {group: max(cds.values()) for group, cds in groups.items() if len(cds) > 1}
    return _shared_cds[1]


JUMP_SAMPLE = 0.5        # tiles between the points of a jump's line checked for walkable ground


def jump_landing(model: Any, me: dict[str, Any], target: dict[str, Any], length: float = JUMP_BACK,
                 solid: frozenset[tuple[int, int]] = frozenset()) -> tuple[float, float] | None:
    """Where a jump backward (the Hunter's Escape) lands: `length` tiles straight away from the
    selected target - the game jumps us away from it, whatever way we face (seen in game, a slant
    included). None when the target stands on our very spot (no way to tell where we would go) or
    a cell on the line isn't walkable (the map's walls, or `solid`: an NPC, a guard, a chest). On a
    map of one-way walls, none either across a side a walk couldn't cross (whether a jump does is not
    known)."""
    dx, dy = float(me["x"]) - float(target["x"]), float(me["y"]) - float(target["y"])
    d = math.hypot(dx, dy)
    if d < JUMP_SAMPLE:
        return None
    ux, uy = dx / d, dy / d
    k = JUMP_SAMPLE
    was = (int(float(me["x"]) + 0.5), int(float(me["y"]) + 0.5))
    while k <= length + 1e-9:
        c = (int(float(me["x"]) + ux * k + 0.5), int(float(me["y"]) + uy * k + 0.5))
        if c in solid or not model.ok(*c):
            return None
        if getattr(model, "one_way", False) and any(model.gate_blocks(a, b) for a, b in model.diag_steps(was, c)):
            return None
        was = c
        k += JUMP_SAMPLE
    return float(me["x"]) + ux * length, float(me["y"]) + uy * length


def damage_rate(s: Skill, weight: float, gcd: float, unpenalized: bool = False) -> float:
    """Attack per global cooldown a press takes: a channel is that much longer, so a 4.5 s
    Pyroblast is no filler beside an instant Fireball of the same attack."""
    cast = 0.0 if unpenalized else (s.get("cast") or 0)
    return (s.get("attack") or 0) * weight / (1 + cast / gcd)


# roles never pressed by the farming bot (solo): they need a party, a place, or a moment we can't see
NEVER = {"teleport", "resurrect", "party_buff", "taunt", "heal", "dispel", "anti_heal", "reactive"}
# Roles whose cast hits nothing: the no-damage count ignores them, and one the game wouldn't cast
# says nothing about whether the monster can be hit.
CALM_ROLES = ("heal", "party_buff", "self_buff", "dispel", "defensive", "mobility")
# What the player may say about each skill (profile skill_use): the bot decides; never; only when HP
# is low; whenever it is ready in a fight, ahead of the bot's own choice.
SKILL_USES = ("auto", "never", "emergency", "ready")
# Roles a "ready" skill still isn't pressed for: they move us or need a dead teammate.
NEVER_READY = {"teleport", "resurrect"}
# Roles aimed at ourselves: pressed with the stationary key, so they never walk us anywhere.
SELF_ROLES = ("heal", "party_buff", "self_buff", "dispel", "defensive")
_know: dict[str, list[Skill]] | None = None
_talents: dict[str, str] | None = None


def is_foe(e: dict[str, Any]) -> bool:
    """A living monster: the game's own kind when the agent reports it (v22: NPCs, critters, guards
    and others' summons are not monsters), else a negative id with an ordinary monster's HP."""
    if "side" in e:
        return e.get("kind") == "monster" and (e.get("hp") or 0) > 0
    return e["id"] < 0 and 0 < (e.get("hp") or 0) < 20000000


def hp_pct(me: dict[str, Any]) -> float:
    """HP as a percentage of max HP, from a `mem self` / snapshot record."""
    return 100.0 * (me.get("hp") or 0) / max(1, me.get("maxhp") or 1)


def magic_short(s: Skill, have: float, top: float) -> bool:
    """MP `have` of `top` can't pay for the heal s: its cost is the skill's own (skills.json: a share
    of max MP)."""
    return have < top * float(s.get("mana_pct") or HEAL_MP_PCT) / 100.0


def rest_goal(p: dict[str, Any]) -> float:
    """The HP percent a rest waits for: rest_until, but never under rest_below. A goal under the mark a
    rest starts at would be reached at once, and the farm would rest again and again without fighting."""
    return max(float(p.get("rest_until", 90)), float(p.get("rest_below", 60)))


def knowledge() -> dict[str, list[Skill]]:
    """{class: [its skills]}, from data/skills.json."""
    global _know
    if _know is None:
        got: dict[str, Any] = datafile.read_or("skills.json", dict, {})
        know: object = got.get("classes")
        _know = cast("dict[str, list[Skill]]", know) if json.is_object(know) else {}
    return _know


def class_of_skills(learned: set[str]) -> str | None:
    """The class whose skills these learned skill names are (most in common), None when none match."""
    know = knowledge()
    best = max(know, key=lambda c: len(learned & {s["name"] for s in know[c]}), default=None) if learned else None
    return best if best and learned & {s["name"] for s in know[best]} else None


def talent_texts() -> dict[str, str]:
    """{talent name: its text} for every class, from data/skills.json."""
    global _talents
    if _talents is None:
        got: dict[str, Any] = datafile.read_or("skills.json", dict, {})
        talents: object = got.get("talents")
        texts: dict[str, str] = {}
        try:
            if json.is_object(talents):
                texts = {t["name"]: t.get("text", "") for rows in talents.values() for t in rows}
        except (TypeError, KeyError, AttributeError):
            texts = {}
        _talents = texts
    return _talents


class _PickView:
    """What one pick weighs, worked out once: the target's distance, our HP, the pack round the
    target and the monsters on top of us, and the skills' scores."""

    def __init__(self, book: SkillBook, snap: dict[str, Any], target: dict[str, Any], skills: list[Skill], up: int,
                 now: float) -> None:
        me = snap["self"]
        self.book, self.target, self.skills, self.up, self.now = book, target, skills, up, now
        self.dist = math.hypot(target["x"] - me["x"], target["y"] - me["y"])
        self.hp_share = hp_pct(me)
        # monsters only: drops come in as nameless 1-HP "monsters" (eight lay round the character
        # in turkey cave) and our own traps carry a skill's name
        from .bot import skill_things
        foes: list[dict[str, Any]] = [e for e in snap["entities"] if is_foe(e)
                and (e.get("maxhp") or 0) > 1 and (e.get("name") or "").strip()
                and e["name"].strip().lower() not in skill_things()]
        self.me, self.foes = me, foes
        self.pack = sum(1 for e in foes if math.hypot(e["x"] - target["x"], e["y"] - target["y"]) <= PACK_RADIUS)
        self.near_me = sum(1 for e in foes if math.hypot(e["x"] - me["x"], e["y"] - me["y"]) <= 3.0)
        self.big = (target.get("maxhp") or target.get("hp") or 0) >= LONG_FIGHT_HP * max(1, me["maxhp"])
        self.weight: Callable[[Skill], float] = book.combos.weight if book.combos else (lambda s: 1.0)
        self.gcd = book.gcd()
        self.counted: dict[str, int] = {}     # area skill -> monsters it was counted to hit (_damage_choice)

    def in_range(self, s: Skill) -> bool:
        return self.book.reaches(s, self.dist)

    def area_hits(self, s: Skill) -> int:
        """How many monsters an area skill would hit now, by its shape (see CONE): an arc towards
        the target, a ring round us, or an area round the target. A skill whose text gives no
        shape counts the pack round the target, as before. At most its number of targets."""
        text = s.get("text", "")
        n: int | None = None
        cone, ahead, ring = CONE.search(text), AHEAD.search(text), RADIUS.search(text)
        if cone:
            n = self._in_arc(float(cone.group(1)), float(cone.group(2)))
        elif ahead:
            n = self._in_arc(float(ahead.group(1)), AHEAD_DEGREES)
        elif ring and AT_TARGET.search(text):
            n = self._round(self.target, float(ring.group(1)))
        elif ring:
            n = self._round(self.me, float(ring.group(1)))
        if n is None:
            return self.pack
        more = ADDITIONAL.search(text)
        most = 1 + int(more.group(1)) if more else int(s.get("targets") or n)
        return min(n, most)

    def _in_arc(self, reach: float, degrees: float) -> int:
        """Monsters within reach of us and inside the arc of that many degrees aimed at the target."""
        reach, half = reach + 0.5, degrees / 2 + CONE_SLACK
        mx, my = self.me["x"], self.me["y"]
        aim = math.atan2(self.target["y"] - my, self.target["x"] - mx)
        n = 0
        for e in self.foes:
            d = math.hypot(e["x"] - mx, e["y"] - my)
            if d > reach:
                continue
            off = abs((math.degrees(math.atan2(e["y"] - my, e["x"] - mx) - aim) + 180) % 360 - 180)
            if d < 0.5 or off <= half:
                n += 1
        return n

    def _round(self, centre: dict[str, Any], radius: float) -> int:
        """Monsters within radius of centre (us, or the target)."""
        return sum(1 for e in self.foes if math.hypot(e["x"] - centre["x"], e["y"] - centre["y"]) <= radius + 0.5)

    def score(self, s: Skill) -> float:
        """Attack per global cooldown its press takes, a channel counting longer (damage_rate)."""
        unpenalized = self.book.unpenalized(s)
        return damage_rate(s, self.weight(s), self.gcd, unpenalized=unpenalized)

    def first(self, role: str | tuple[str, ...], cond: Callable[[Skill], bool] = lambda s: True) -> Skill | None:
        """The hardest hitter of these roles."""
        roles = role if isinstance(role, tuple) else (role,)
        c = [s for s in self.skills if s.get("role") in roles and self.in_range(s) and cond(s)]
        return max(c, key=lambda s: (self.score(s), s.get("bonus_pct") or 0, s["page"] == self.up), default=None)

    def running(self, s: Skill) -> bool:
        """Our damage over time from this skill is still on the target (its text's "for N
        seconds"): casting it again only restarts it. Mind Whip has no cooldown at all."""
        d = self.book.duration(s)
        t = self.book.landed.get((s["name"], self.target.get("id")))
        return d is not None and t is not None and self.now - t < d - 1.5


def cooling_for_one_press(sb: SkillBook, now: float) -> bool:
    """gcd_wait for a skill pressed once (a heal of the pet or of a teammate). A fight's moment to press
    comes BURST_EARLY before the global cooldown ends, for presses repeated until cast: a single one is
    refused then, so that last part is waited out, not left to an attack each time. True while more of
    the cooldown than that is left."""
    if not sb.gcd_wait(now):
        return False
    wait = sb.ready_in(now)
    if wait > BURST_EARLY:
        return True
    sb.b.sleep(wait)
    return False


def speed_share(x: Skill) -> int:
    """The movement speed a skill adds, in percent ("Increase 50% movement speed"), else 0."""
    m = re.search(r"(\d+)% movement speed", x.get("text", ""), re.I)
    return int(m.group(1)) if m else 0


class SkillBook:
    """The character's skills on keys, with cooldown timing and a pick() for each moment."""

    pts: int | None = None   # see __init__: the last T-key reading of rage / marks / combos
    pts_at = 0.0
    pts_delta = 0
    born = 0.0                                   # see __init__: casts before it aren't logged
    combos: combo_rules.Combos | None = None     # see __init__
    play: assassin.Play | None = None            # the Assassin's own order (load)
    ice: mage.MageIce | None = None              # the Mage's ice: its freezes and room for a channel (_take)
    last_gcd_cast: tuple[str, float] | None = None
    last_gcd_target: int | None = None
    paced_gaps: list[float] | None = None  # None until this book starts issuing attacks
    burst_sent_at: float | None = None
    target_id: int | None = None
    on_the_move = False      # picking for a shot on the way: instant skills only (move_shot)
    ring_press: str | None = None    # a skill the last pick chose to go off round us (the Mage's ice), until the next
    # the last press taken as cast without a report (unheard): the skill, and until when presses of it go on
    trusted: tuple[str, float] | None = None
    moving_fight = False     # ... in a whole fight on the way: its instant buffs too (fighting._OnTheWay)
    cls: str | None = None                       # the character's class, from its learned skills
    hearing = False                              # the run's connection hears the silent skills' sounds (load)
    sound_cursor = 0                             # the agent's sequence number of the newest sound read
    last_press_skill: str | None = None          # the skill of last_press
    talents: frozenset[str] = frozenset()        # the activated talents (load)
    swap_attack: Any = None                      # the game's follow / stationary swap, as last read
    told: frozenset[str] = frozenset()           # the lines of this reading of the skills (_say)...
    told_before: frozenset[str] = frozenset()    # ... and of the one before, not said again
    _last_big = False                            # the last pick's target was a long fight (fallback)
    slots: dict[int, list[Skill]]                # page -> the skills on its keys
    agent_version = 0
    me_id: int | None = None
    want_follow = False
    alt = False
    trips: list[float]
    casts_done = 0
    _page = 0
    _page_at = 0.0
    _uses_points: bool
    _healer: Skill | None
    _pending_channelling = False
    _available_to_channel_without_penalty = False
    _saving_pyroblast_for_next = False
    _last_pack_size = 1      # the monsters the Elf's freed channel is chosen by (_channel_pack)
    burst_pick = False      # a pick under way whose press the fight repeats until the game casts it
    channel_retries = 0      # times the free channel of now was given back after a burst that cast nothing
    channel_due = 0.0        # when such a channel is given back, no report of its cast still to come (0: none)
    page_two: list[str]          # skill_page_one: the page-2 skills left alone (_read_slots)

    def __init__(self, bot: Parts, *, game_folder: str | None = None, both_pages: bool = False,
                 quiet: bool = False) -> None:
        self.b = bot
        self.quiet = quiet      # read for one thing (the teleport's shield): says nothing of the keys
        self.game_folder = game_folder
        self.both_pages = both_pages   # skill_page_one doesn't apply: the Keyboard Manager's own book
        self.ok = False
        self.used: dict[str, float] = {}          # skill name -> last press time
        self.can_flip = True    # the page key reaches the game (agent v8 knows Caps Lock)
        self.page_key = gamekeys.PAGE_TURN_DEFAULT   # the game's page key (load() reads input.ini)
        # Casts the game confirmed (agent v9 `casts`: IN op=41 "caster,seq,Level N Skill"). Live
        # 2026-10-04: one cast per ~1.2 s while the bot pressed every 0.35 s, so a press is not a
        # cast. With casts we time cooldowns from the real cast and wait out the global cooldown.
        self.confirm = False
        self.cast_seen = 0       # agent clock (ms) of the newest cast read
        self.last_cast = 0.0     # clock_for(self.b).time() of our newest confirmed cast inside the global cooldown
        self.last_gcd_cast = None   # (name, time) of that cast
        self.pending_target: dict[str, int | None] = {}    # skill name -> the target id it was pressed at
        self.landed: dict[tuple[str, int | None], float] = {}     # (skill name, target id) -> when our cast landed there
        self.dealt: dict[tuple[str, int | None], int] = {}     # ... and the HP it took from the target (combos)
        self.downed: dict[int, float] = {}       # monster id -> when a cast of ours left it at 0 HP
        self.swings: dict[int, list[float]] = {}  # monster id -> when it last swung at us (channel_safe)
        self.target_id = None
        self.combos = None
        self.gaps: list[float] = []           # seconds between our consecutive casts -> the global cooldown
        self.pending: dict[str, float] = {}   # skill name -> press time, until a cast confirms it or it lapses
        self.last_press = 0.0
        self.press_confirmed = True   # the game cast something since our last press
        self.buff_tried: dict[str, float] = {}     # buff name -> last press, so one the game won't cast isn't spammed
        self.dispel_try: tuple[float, int] | None = None   # (press time, debuffs before) of the last dispel
        self.no_dispel: int | None = None    # a debuff count our dispel couldn't lower: not tried again at that count
        self.refused: dict[str, float] = {}  # skill name -> not offered again until (the game wouldn't cast it)
        # skills the game may cast without a word (classplay unheard): the last press of each (when, our HP %),
        # and those a cast report was seen of, which the game does say
        self.blind: dict[str, tuple[float, float | None]] = {}
        self.reported: set[str] = set()
        # Accumulation points from the T key (agent v22 `points`): rage, marked targets, combos.
        # Between two readings our own confirmed casts move them (rage gained or spent, marks used).
        self.pts = None          # the last reading
        self.pts_at = 0.0        # when the game answered it (clock_for(self.b).time())
        self.pts_delta = 0       # what our casts since then added (rage) or took away
        self.death_seen = 0.0    # when a target of ours was last seen dead (forget_target): its marks went with it
        self.hit_by_us: dict[int, float] = {}    # monster id -> when a cast of ours last hit it (last_death)
        self.last_look: dict[str, Any] | None = None     # the last pick's snapshot (strikers_within)
        self.last_target: dict[str, Any] | None = None   # ... and its target (emergency's control skills)
        self.last_look_at = 0.0                          # ... and when (LOOK_FRESH)
        self.predicted: dict[str, tuple[int, float]] = {}   # area skill -> (monsters counted to hit, press time)
        # The agent keeps our last 256 casts and a new book reads them all once: the field log
        # takes only the casts from its making on, so no cast goes there twice.
        self.born = clock_for(self.b).time()
        self._pending_channelling = False
        self._available_to_channel_without_penalty = False
        self.load()

    @property
    def class_play(self) -> classplay.ClassPlay:
        """The profile of our class (classplay.py): how it fights, its own skill rules and sounds."""
        return classplay.of(self.cls)

    @property
    def chain(self) -> elf_combos.ElfChain | None:
        """Our class's combo module (the Elf's fire chain, classplay module), while combos are on."""
        combos: Any = getattr(self, "combos", None)       # (a test's book may hold a stand-in)
        chain: elf_combos.ElfChain | None = getattr(combos, "chain", None)
        return chain

    # The Elf chain's state as the picker sees it: the chain's own while there is one, else kept here.
    @property
    def pending_channelling(self) -> bool:
        chain = self.chain
        return chain.pending_channelling if chain is not None else self._pending_channelling

    @pending_channelling.setter
    def pending_channelling(self, value: bool) -> None:
        self._pending_channelling = value
        chain = self.chain
        if chain is not None:
            chain.pending_channelling = value

    @property
    def available_to_channel_without_penalty(self) -> bool:
        chain = self.chain
        return chain.available_to_channel_without_penalty if chain is not None else self._available_to_channel_without_penalty

    @available_to_channel_without_penalty.setter
    def available_to_channel_without_penalty(self, value: bool) -> None:
        self._available_to_channel_without_penalty = value
        chain = self.chain
        if chain is not None:
            chain.available_to_channel_without_penalty = value

    @property
    def saving_pyroblast_for_next(self) -> bool:
        chain = self.chain
        return chain.saving_pyroblast_for_next if chain is not None else self._saving_pyroblast_for_next

    @saving_pyroblast_for_next.setter
    def saving_pyroblast_for_next(self, value: bool) -> None:
        self._saving_pyroblast_for_next = value
        chain = self.chain
        if chain is not None:
            chain.saving_pyroblast_for_next = value

    def _freed_channel(self, v: _PickView, skills: list[Skill], wanted: list[Skill]) -> Skill | None:
        """The channel a combo freed, to press now: the one the pack calls for (ElfChain.channel_name),
        the other one left out of this pick; None with no channel freed. With no Blazing Storm to press
        and a dying target with others round it, the freed Pyroblast is kept for the next."""
        chain = self.chain
        if chain is None or not self.available_to_channel_without_penalty:
            return None
        required = chain.channel_name()
        skills[:] = [s for s in skills if s["name"] not in self.class_play.combo_channels or s["name"] == required]
        wanted[:] = [s for s in wanted if s["name"] not in self.class_play.combo_channels or s["name"] == required]
        channel = chain.channel_pick(lambda name: next((s for s in skills
                                                        if s["name"] == name and v.in_range(s)), None))
        if channel and v.pack >= 2 and self._lacks_storm(v):
            channel = self._adjust_pyroblast_target(channel, v.target, v)
        return channel

    def _lacks_storm(self, v: _PickView) -> bool:
        """No Blazing Storm for the bot to press: on no key, set to Never, or on a page that can't be
        turned to. The Elf's freed channel is then Pyroblast, whatever the pack."""
        storm = next((s for pg in self.pages(v.up) for s in self.slots.get(pg, [])
                      if s["name"] == elf_combos.BLAZING_STORM), None)
        return storm is None or not self.allowed(storm, self.low_hp(v.me))

    def _channel_pack(self, v: _PickView) -> int:
        """The monsters the Elf's freed channel is chosen by (ElfChain.channel_name): those Blazing Storm
        would hit, counted by its shape as for any area skill (an arc 20 yards out, 180 degrees wide).
        With no Blazing Storm to press (_lacks_storm), one. No Elf: the pack."""
        if self.chain is None:
            return v.pack
        if self._lacks_storm(v):
            return 1
        storm = self.skill(elf_combos.BLAZING_STORM)
        return v.area_hits(storm) if storm is not None else 1

    def _swing_breaks(self, s: Skill, now: float) -> bool:
        """A channel a monster's next swing would break before it ends (channel_safe). The Elf's
        combo channels keep their own rules (Blazing Combo makes them instant), and an unpenalized
        one has no channel to break."""
        if not s.get("cast") or s.get("role") in NEVER:
            return False
        if s["name"] in self.class_play.combo_channels:
            return False
        if self.unpenalized(s):
            return False
        return not self.channel_safe(s, now)

    def unpenalized(self, s: Skill) -> bool:
        """One of the class's combo channels while a combo has freed it of its channel (Pyroblast
        after Blazing Combo): instant and ready, with the range it always has."""
        return s.get("name") in self.class_play.combo_channels and self.available_to_channel_without_penalty

    def _channeling_restricted(self, s: Skill) -> bool:
        if s["name"] in self.class_play.combo_channels:
            return not self.available_to_channel_without_penalty
        chain = self.chain
        return chain is not None and chain.channeling_restricted(s)

    def _read_slots(self, attack_keys: dict[str, int], names: dict[int, str], info: dict[str, Skill],
                    keys: list[str]) -> None:
        """self.slots, page -> [skill dict with "key"], from the game's skill keys 1-20.
        skill_page_one: the player's page 2 is left alone - its skills are on no key for the bot, so
        nothing ever turns the page there (a player saw it turn for skills they never use). They are
        kept by name in page_two, so they aren't called "on no skill key" (tell_missing)."""
        page_one = bool(self.b.p.get("skill_page_one")) and not getattr(self, "both_pages", False)
        self.slots = {}
        self.page_two = []
        for idx, sid in attack_keys.items():
            i = int(idx)
            name = names.get(sid)
            if not name or not 1 <= i <= 20:
                continue
            page, n = divmod(i - 1, 10)
            if page and page_one:
                if name not in self.page_two:
                    self.page_two.append(name)
                continue
            s = dict(info.get(name, {"name": name, "role": "single_target"}))
            s["key"] = (PAGE_TWO if self.by_slot(page) else "") + keys[n]
            s["slot"] = i
            s["use"] = self.use_of(name)
            rule = self.class_play.use(name)
            if s["use"] == "auto" and rule.kind == "never_farm":
                s["use"] = "never"        # the class profile's choice while the player leaves it to the bot
            elif s["use"] == "auto" and rule.kind != "auto":
                s["rule"] = rule
            have = [x for x in self.slots.setdefault(page, []) if x["name"] == name]
            if not have:
                self.slots[page].append(s)

    def load(self) -> None:
        try:
            self.agent_version = int(self.b.a.send("version").split()[1])
        except (ValueError, IndexError):
            self.agent_version = 0
        self.confirm = self.agent_version >= 9
        self.combos = None
        self.play = None
        self.me_id = None
        sk = self.b.a.json("mem skills")
        if not json.is_object(sk) or "combat" not in sk:
            return
        keys, page_key = self._game_keys()
        self._take(sk, keys, page_key, self._swap_attack())

    def reread(self) -> None:
        """After a pause (reading.check): the skill keys and the talents read again, for the player may
        have moved a skill or changed a talent meanwhile. Cooldowns under way and what the casts had set
        up stay, and nothing the last reading said is said again. A reading that fails or finds no skill
        on a key changes nothing: everything is asked of the game before anything is replaced."""
        sk = self.b.a.json("mem skills")
        if not self._holds_skills(sk):
            return
        keys, page_key = self._game_keys()
        swap = self._swap_attack()
        self._take(sk, keys, page_key, self.swap_attack if swap is None else swap)

    @staticmethod
    def _holds_skills(sk: object) -> bool:
        """A `mem skills` answer worth taking in place of what is known: the skills, the talents, and at
        least one learned skill on a skill key."""
        if not json.is_object(sk):
            return False
        rows, talents, attack_keys = sk.get("combat"), sk.get("talents"), sk.get("attack_keys")
        if not json.is_array(rows) or not json.is_array(talents) or not json.is_object(attack_keys):
            return False
        learned = {r.get("id") for r in rows if json.is_object(r)}
        return any(sid in learned for sid in attack_keys.values())

    def _game_keys(self) -> tuple[list[str], str]:
        """(the keys of attack 1-10, the skill page's key) as the game binds them (input.ini)."""
        if self.game_folder is None:
            return gamekeys.attack_key_list(), gamekeys.page_turn_key()
        binds = gamekeys.read(self.game_folder)
        return gamekeys.attack_keys_with_defaults(binds), binds.get("W_ATTACK_PAGETURN") or gamekeys.PAGE_TURN_DEFAULT

    def _swap_attack(self) -> Any:
        """The F1 option "swap hot keys for follow enemy attack and stationary attack"; None when the game
        can't say."""
        modes = self.b.a.json("mem modes")
        return modes.get("swap_attack") if json.is_object(modes) else None

    def _take(self, sk: dict[str, Any], keys: list[str], page_key: str, swap: Any) -> None:
        """The book made from a `mem skills` answer: at the start (load), and again after a pause
        (reread)."""
        self.told_before, self.told = self.told, frozenset()
        heard_before, cls_before = self._silent_on_keys(), self.cls
        names: dict[int, str] = {r["id"]: r["name"] for r in sk["combat"]}
        talents = combo_rules.active_talents(sk)
        self.talents = frozenset(talents)
        # the class is the one whose skill list holds most of ours
        know = knowledge()
        learned = set(names.values())
        self.cls = max(know, key=lambda c: len(learned & {s["name"] for s in know[c]}), default=None)
        ice = self.class_play.ice
        if ice is None:
            self.ice = None
        elif self.ice is None or self.cls != cls_before:
            self.ice = ice(self)          # (kept on a reread: what it holds still stands)
        info: dict[str, Skill] = {s["name"]: s for s in know.get(self.cls or "", [])}
        if page_key != self.page_key:
            self.page_key, self.can_flip = page_key, True     # (a key that couldn't be sent may now be)
        self._read_slots(sk["attack_keys"], names, info, keys)
        self.__dict__.pop("_healer", None)          # both are worked out from the keys when first asked
        self.__dict__.pop("_uses_points", None)
        self.ok = bool(self.slots)
        # Follow attack (walks to the target) or stationary attack: the plain attack key does one,
        # Alt + key the other, and the F1 option "swap hot keys for follow enemy attack and
        # stationary attack" (world.p bit 1024, agent v10 `mem modes`) decides which.
        # Ranged players tick it so plain keys shoot standing still; melee players untick it so
        # plain keys walk them in. We read it and press whatever gives the wanted behaviour.
        style = self.b.p.get("attack_style", "auto")
        want_follow = (self.cls in FOLLOWERS) if style == "auto" else (style == "follow")
        self.want_follow = want_follow    # the attack keys walk us to the target (fighting.follows)
        self.swap_attack = swap
        self.alt = swap is not None and want_follow == bool(swap)   # plain key does the other one
        for pg in self.slots.values():
            for x in pg:
                # heals, buffs and dispels never walk us anywhere: always the stationary key
                x["still"] = x["key"] if swap is None or swap else "alt+" + x["key"]
                if self.alt:
                    x["key"] = "alt+" + x["key"]
        self.tell_missing(learned)
        if self.page_two:
            # (said with nothing on page 1 too: that player's bot has no skill to press)
            self._say(_("skill page 2 left alone (only the skills of page 1 are used): {skills}",
                        skills=", ".join(sorted(self.page_two))), speak=not self.ok)
        if self.ok:
            on = ", ".join("%s=%s" % (s["key"], s["name"]) for s in self.slots.get(0, []))
            self._say(_("{cls} skills on keys: {keys}", cls=self.cls or "?", keys=on))
            self._say(_("attacks {how}", how=_("walk to the enemy") if want_follow else _("stand still")))
            if self.page_key != gamekeys.PAGE_TURN_DEFAULT and self.slots.get(1):
                self._say(_("the skill page turns with {key} (the game's key for it)", key=self.page_key))
            if not self.hearing or self._silent_on_keys() != heard_before:
                self._listen_for_silent()
            same_class = self.cls == cls_before
            self._take_combos(talents, same_class)
            play = self.class_play.play
            if play is None:
                self.play = None
            elif self.play is not None and same_class:
                self.play.set_talents(talents)
            else:
                # (the class's own order, not the talents' combos: it stays with "Use the combos" off)
                self.play = play(self, talents)
            self._tell_channels_left_out()

    def _take_combos(self, talents: set[str], same_class: bool) -> None:
        """The talents' combos for the skills now on keys. Those already running keep what the casts set
        up (primed skills, the critical streak, the fire elements, a freed channel)."""
        combos: combo_rules.Combos | None = None
        if self.b.p.get("use_combos", True):
            # combos only build on skills the player lets the bot press
            on_keys = {x["name"] for row in self.slots.values() for x in row if x.get("use") != "never"}
            combos = self.combos if same_class else None
            if combos is None:
                combos = combo_rules.Combos(self, talents, on_keys,
                                            crits=self.agent_version >= combo_rules.CRIT_AGENT)
            else:
                combos.set_talents(talents, on_keys)
            combos.tell(self._say)
            if not (combos.rules or combos.bonus or self.class_play.module is not None):
                combos = None
        self.combos = combos
        chain = self.chain
        if chain is None:
            self._pending_channelling = self._available_to_channel_without_penalty = False
            self._saving_pyroblast_for_next = False
            self.channel_due = 0.0
        elif not chain.has_talent(elf_combos.BLAZING_COMBO):
            chain.reset_chain()           # no Blazing Combo any more: no channel is freed
            self.channel_due = 0.0

    def _tell_channels_left_out(self) -> None:
        """A class channel that only a combo frees (the Elf's Pyroblast and Blazing Storm) is never pressed
        without that combo, whatever its use is set to: said when the skills are read, so that "Whenever it's
        ready" isn't believed."""
        chain = self.chain
        if chain is not None and chain.has_talent(elf_combos.BLAZING_COMBO):
            return
        for row in self.slots.values():
            for x in row:
                if x["name"] in self.class_play.combo_channels and x.get("use") == "ready":
                    self._say(_("{skill} is left out although set to Whenever it's ready: it is only cast "
                                "with the Blazing Combo talent and \"Use the combos of the activated talents\" "
                                "ticked", skill=x["name"]), speak=True)

    def reaches(self, s: Skill, dist: float) -> bool:
        """Whether this skill's own range reaches a target that far away. A cast from past it is
        refused by the server (the fight then only wastes a burst), so the distance is measured
        against the skill's range exactly: the 0.5 that used to be added let a 20-yard skill be
        pressed at 20.5 (live: a Hunter whose monster stepped past 20 kept casting at it). A channel
        a combo freed (unpenalized) has the same range: past TARGET_REACH the game sends nothing.
        A skill this pick chose to go off round us (ring_press) reaches whatever the target."""
        if self.ring_press is not None and s.get("name") == self.ring_press:
            return True
        r = s.get("range")
        return r is None or dist <= r

    def use_of(self, name: str) -> str:
        """The player's choice for this skill (SKILL_USES): skill_use by name, else
        skill_use_others for a skill the list doesn't name."""
        p = self.b.p
        uses: dict[str, str] = p.get("skill_use") or {}
        use = uses.get(name) or p.get("skill_use_others", "auto")
        return use if use in SKILL_USES else "auto"

    @staticmethod
    def allowed(x: Skill, urgent: bool = False) -> bool:
        """The player lets the bot press it now: not "never", and "emergency" ones only when urgent."""
        use = x.get("use", "auto")
        return use != "never" and (use != "emergency" or urgent)

    def low_hp(self, me: dict[str, Any]) -> bool:
        """HP is low enough for the skills kept for emergencies."""
        p = self.b.p
        return hp_pct(me) < max(p.get("emergency_below", 50), p.get("defend_below", 40))

    def follow_key(self) -> str | None:
        """The key that walks us to the target and hits it there: the base attack on the page that is
        up (else on the second page, where it is pressed by its slot), on its follow key. None without
        one."""
        up = self.page()
        for pg in (up, 1 - up):
            if pg != up and not self.by_slot(pg):
                continue
            base = [x for x in self.slots.get(pg, []) if x.get("role") == "base_attack" and self.allowed(x)]
            if base:
                key: str = base[0]["key"]
                return key
        return None

    def page(self) -> int:
        now = clock_for(self.b).time()
        if now - self._page_at < 0.5:
            return self._page
        u: Any = self.b.ui()
        p = u.get("attack_page", 0) if u else 0
        self._page, self._page_at = (0 if p not in (0, 1) else p), now
        return self._page

    def flip_to(self, want: int) -> bool:
        """The page key (W_ATTACK_PAGETURN, Caps Lock as shipped) until the game shows page want.
        False if it can't."""
        if not self.can_flip:
            return False
        for _i in range(2):
            if self.page() == want:
                return True
            self.b.wait_keys_free()
            self._page_at = 0           # the page is about to change: read it again
            self.b.note_page_turn()
            r = self.b.a.send("key %s 60" % getattr(self, "page_key", gamekeys.PAGE_TURN_DEFAULT))
            if not r.startswith("tapped"):
                self.can_flip = False   # an agent older than v8 (no Caps Lock key), or a key it can't send
                self.b.log(_("can't switch the skill page yet ({why}); using the page that is up", why=r))
                return False
            self.b.sleep(0.15)
        return self.page() == want

    def by_slot(self, page: int) -> bool:
        """Skills of this page are pressed as their slots whatever page is up: the second page's, while
        the bot presses slots and the agent takes 11-20 (agent 92). Else the page key turns to them."""
        return (page == 1 and bool(getattr(self.b, "agent_slots", False))
                and bool(getattr(self.b, "agent_page_slots", False)))

    def bring(self, page: int) -> bool:
        """Make a skill of this page pressable with a press of its key: nothing to do for a page pressed
        by slot or already up, else the page is turned to. False if it can't be. A Shift cast goes by
        the keyboard whatever the page, and needs its page up (press_support's by_keys)."""
        return self.by_slot(page) or self.page() == page or self.flip_to(page)

    def pages(self, up: int) -> list[int]:
        """The pages whose skills can be pressed now, the one up first."""
        other = 1 - up
        return [up, other] if self.can_flip or self.by_slot(other) else [up]

    @staticmethod
    def cd_group(s: Skill) -> str:
        """Skills whose text says "share CD with X" cool down together with X. When X's own text
        names this one back (Kidney Strike and Leap Gouge), the pair is one group under the first
        name of the two: each naming the other, they were two groups and never shared."""
        other = _shares_with(s.get("text", ""))
        if other is None:
            return s["name"]
        back = _skill_named(other)
        if back is not None and _shares_with(back.get("text", "")) == s["name"]:
            return min(s["name"], other)
        return other

    def full_cd(self, s: Skill) -> float:
        """The cooldown s goes by: its own, or its group's (cd_group) when that is longer. Furious
        Recovery's text gives none, only "share CD with Ignore the Pain": taken as none, it was pressed
        0.3 s after either of the two, in a cooldown that still ran."""
        return max(float(s.get("cd") or 0.0), shared_cooldowns().get(self.cd_group(s), 0.0))

    def _cooldown(self, s: Skill) -> float:
        combos = getattr(self, "combos", None)
        return max(0.0, self.full_cd(s) - (combos.cd_less(s["name"]) if combos else 0))

    def _no_magic_for(self, s: Skill, now: float) -> bool:
        """s is a heal, the quick one or a big one (a totem, Light of Miracles), and our MP, as the bot
        last looked (Bot.heal_magic), can't pay for it: pressed on anyone - us, the pet, a teammate - it
        would only be refused. Not while a skill of ours makes heals free."""
        magic: tuple[float, float] | None = getattr(getattr(self, "b", None), "heal_magic", None)
        if s.get("role") != "heal" or not isinstance(magic, tuple) or not magic_short(s, *magic):
            return False
        return not self._heals_free(now)

    def _heals_free(self, now: float) -> bool:
        """Is a skill of ours on whose form heals cost no magic (Soul of Redemption, 10 seconds)?"""
        return any("without costing mana" in x.get("text", "").lower()
                   and now - self.used.get(self.cd_group(x), -math.inf) < (self.duration(x) or 0)
                   for row in self.slots.values() for x in row)

    def ready(self, s: Skill, now: float) -> bool:
        if s["name"] in self.class_play.combo_channels and self.available_to_channel_without_penalty:
            return True
        if self._no_magic_for(s, now):
            return False
        refused: dict[str, float] = getattr(self, "refused", {})     # a book a test made without __init__
        if refused.get(s["name"], 0) > now:
            return False
        if now - self.pending.get(s["name"], 0) < PENDING_CAST_WINDOW + (s.get("cast") or 0):
            return False          # pressed a moment ago; its cast may still be on the way
        return now - self.used.get(self.cd_group(s), 0) >= self._cooldown(s) + 0.3

    def skill(self, name: str) -> Skill | None:
        slots: dict[int, list[Skill]] = getattr(self, "slots", {})     # none before load() read the keys
        return next((x for row in slots.values() for x in row if x["name"] == name), None)

    def ready_by(self, name: str, at: float) -> bool:
        """The skill on our keys will be ready by then (ignoring a press still on its way)."""
        x = self.skill(name)
        if x is None or x.get("use") == "never":
            return False
        if x["name"] in self.class_play.combo_channels and self.available_to_channel_without_penalty:
            return True
        return at - self.used.get(self.cd_group(x), 0) >= self._cooldown(x) + 0.3

    def clear_cooldown(self, name: str) -> bool:
        """Apply a talent reset to the skill's tracked cooldown."""
        x = self.skill(name) or {"name": name}
        group = self.cd_group(x)
        self.used.pop(name, None)
        self.used.pop(group, None)
        refused: dict[str, float] = getattr(self, "refused", {})
        refused.pop(name, None)
        return True

    def cut_cooldown(self, name: str, seconds: float) -> None:
        """The game took seconds off this skill's cooldown."""
        x = self.skill(name) or {"name": name}
        for k in {name, self.cd_group(x)}:
            if k in self.used:
                self.used[k] -= seconds

    def burst_time(self, name: str) -> float:
        """How long to keep pressing for a cast: a channelled skill's report comes when the
        channel ends (Ice Arrow's arrives 1.5 s after the press), so it gets that much longer."""
        x: dict[str, Any] = self.skill(name) or {}
        return BURST_MAX + (x.get("cast") or 0)

    @staticmethod
    def cost(x: Skill) -> int:
        """The rage or combos a skill spends (skills.json), 0 for the rest."""
        return x.get("rage_cost") or x.get("combo_cost") or 0

    def uses_points(self) -> bool:
        """True when this character's keys hold skills that need points: rage or combo spenders, or
        a Hunter's Marked Shot / Burst Shot. Only then is the T key worth pressing."""
        if not hasattr(self, "_uses_points"):
            self._uses_points = any(self.cost(x) or x["name"] in self.class_play.mark_shots
                                    for row in getattr(self, "slots", {}).values() for x in row)
            combos: combo_rules.Combos | None = getattr(self, "combos", None)
            if combos and combos.of("release"):
                self._uses_points = True      # fire elements for Ignition
        # (the Mage's ice spikes, for the arrow: asked each time, only once enough arrows have hit)
        spikes = self.ice is not None and bool(getattr(self, "combos", None)) and self.ice.reads_spikes()
        return self._uses_points or spikes

    def take_points(self, me: dict[str, Any]) -> None:
        """Fold a new T-key answer from `mem self` in."""
        p: dict[str, Any] = me.get("points") or {}
        if "n" not in p:
            return
        at = clock_for(self.b).time() - p.get("age_ms", 0) / 1000.0
        # The same answer comes back at every look until the next one, its time worked out again each
        # time: a few tenths apart. Taken for a new one, it wiped the rage our casts spent since (an
        # Execute just cast still looked affordable). Answers come at least points_every apart.
        if abs(at - self.pts_at) > 0.5 or int(p["n"]) != self.pts:
            self.pts, self.pts_at, self.pts_delta = int(p["n"]), at, 0
            self.note_points_read(self.pts, at)

    def points(self, now: float | None = None) -> int | None:
        """Rage / marks / combos now: the last reading plus what our casts did since; None when
        there is no fresh reading (no T key, an older agent): then nothing is held back for them."""
        now = now or clock_for(self.b).time()
        if self.pts is None or now - self.pts_at > POINTS_FRESH:
            return None
        return max(0, self.pts + self.pts_delta)

    def last_death(self) -> float:
        """When a monster our casts had hit (and so maybe marked) was last seen dead (downed), or our
        target was gone dead (forget_target). Other deaths in sight - another player's kills on a busy
        map - take no mark of ours with them. 0 before any."""
        downed: dict[int, float] = self.__dict__.get("downed") or {}
        hit: dict[int, float] = self.__dict__.get("hit_by_us") or {}
        ours = max((t for mid, t in downed.items() if mid in hit), default=0.0)
        return max(ours, float(self.__dict__.get("death_seen", 0.0)))

    def sure_marks(self, now: float | None = None) -> int:
        """Marked targets the game showed AFTER the last monster died, 0 otherwise. A mark sits on a
        monster and dies with it, and a reading stays fresh for POINTS_FRESH: a mark read just before
        its monster died still counted, and Burst Shot (6,000 mana, 2 minutes) went off at nothing on
        24 of a Hunter's 64 casts in a week."""
        now = now or clock_for(self.b).time()
        n = self.points(now) if self.class_play.resource == "marks" else None
        if not n or self.pts_at <= self.last_death():
            return 0
        return n

    def base_range(self) -> float:
        """The reach of the class's base attack on our keys (a Hunter's Arcane Shot: 20), else BASE_RANGE."""
        ranges = [float(x["range"]) for row in getattr(self, "slots", {}).values() for x in row
                  if x.get("role") == "base_attack" and x.get("range")]
        return max(ranges, default=BASE_RANGE)

    def affordable(self, x: Skill, now: float | None = None) -> bool:
        """A skill that spends rage or combos only when we have that many. With no fresh reading
        (a fight's start: the T key isn't pressed between fights) it waits for one - the answer is
        a moment away, and a guess cost a whole refused burst each time (live: a Warrior's Battle
        Cry at every fight's start, Execute after every Cleave). Without the T key: yes. A shot at
        the marked targets needs a mark the game showed after the last death (sure_marks)."""
        shots = self.class_play.mark_shots
        if x["name"] in shots:
            now = now if now is not None else clock_for(self.b).time()
            return self.sure_marks(now) > 0 and not any(
                name in self.pending and now - self.pending[name] < PENDING_CAST_WINDOW for name in shots
            )
        need = self.cost(x)
        if not need:
            return True
        if self.play is not None and self.play.holds(x, now or clock_for(self.b).time()):
            return False
        have = self.points(now)
        if have is None:
            return not self.b.p.get("points_key")
        # a skill whose text gives a range ("cost 0-20 combos") goes with the fewest the game takes it with
        # (the class profile's combo_least, tried in game), not only with skills.json's most
        return have >= min(need, self.class_play.combo_least.get(x["name"], need))

    def extended_mark_shot(self, dist: float, now: float) -> bool:
        """A Hunter can stay on a drifting target if a marked shot still reaches it."""
        if not self.class_play.mark_shots or dist <= self.base_range() or not self.sure_marks(now):
            return False
        up = self.page()
        return any(s["name"] in self.class_play.mark_shots and self.affordable(s, now) and self.allowed(s)
                   and self.ready(s, now) and self.reaches(s, dist)
                   for pg in self.pages(up) for s in self.slots.get(pg, []))

    def free_burst_time(self) -> float:
        """How long to keep pressing a channel a combo freed of its channel. It is instant, and pressed
        for less than the global cooldown its own cast starts, so a second one, channelled, can't follow."""
        now = clock_for(self.b).time()
        gcd = self.gcd() * (self.combos.gcd_factor(now) if self.combos else 1.0)
        return min(BURST_MAX, max(BURST_GAP, gcd - FREE_MARGIN))

    def restore_channel(self, name: str) -> None:
        """No press of the free channel cast (a stun, a silence, the monster gone): the game still holds
        it, and pressing had taken it from us. Given back, CHANNEL_RETRIES times at most, and only when
        no report of it has come PENDING_CAST_WINDOW after the press (_give_back_channel): on a lagging
        game it was cast all the same, and pressed again then it would be channelled."""
        now = clock_for(self.b).time()
        again = self.channel_retries < CHANNEL_RETRIES
        if again:
            self.channel_retries += 1
            self.channel_due = self.pending.get(name, now) + PENDING_CAST_WINDOW
        applog.field({"kind": "free_channel", "who": getattr(self.b, "character", None),
                      "ms": int(now * 1000), "skill": name, "cast": False, "again": again})

    def _give_back_channel(self) -> None:
        """The wait restore_channel set is over and no report of the channel came: it is ours again."""
        if self.channel_due and clock_for(self.b).time() >= self.channel_due:
            self.channel_due = 0.0
            self.available_to_channel_without_penalty = True

    def refuse(self, name: str, now: float) -> None:
        """A whole burst of presses and the game cast nothing: most often a skill that spends rage
        or combos we don't have yet (Execute, Whirlwind Slash). Picked again at once, it would take
        every turn between two other skills, each burst a global cooldown not spent hitting.
        Leave it out of the picks for a while; the next best skill goes instead."""
        none: Skill = {}
        x = next((x for row in self.slots.values() for x in row if x["name"] == name), none)
        wait = REFUSED_WAIT_RAGE if (x.get("rage_cost") or x.get("combo_cost")) else REFUSED_WAIT
        if not hasattr(self, "refused"):
            self.refused = {}
        self.refused[name] = now + wait

    def gcd(self) -> float:
        """The game's global cooldown as we see it: the shortest gaps between our own consecutive
        casts (pauses and our own waiting only make gaps longer, never shorter, so the low end is
        the game's real limit; the 2nd shortest guards against one odd reading)."""
        samples = self.gaps if self.paced_gaps is None else self.paced_gaps
        g = sorted(x for x in samples if 0.3 < x < 5)
        return g[1] if len(g) >= 4 else 1.0

    def read_casts(self, me_id: int | None) -> None:
        """Fold the game's confirmed casts into cooldown timing."""
        if not self.confirm:
            return
        r = self.b.a.json("casts %d" % self.cast_seen)
        if not json.is_object(r):
            return
        casts: list[dict[str, Any]] = r.get("casts", [])
        for c in casts:
            self.cast_seen = max(self.cast_seen, c["t"])
            if c["caster"] == me_id:
                self._fold_cast(c, me_id)
            else:
                self._note_downed(c.get("targets") or [], c["t"] / 1000.0)
                if self.ice is not None:
                    self.ice.saw(c)
                self._note_swing(c, me_id)
        # A monster our pet, another player or a damage over time killed is just as dead: the
        # fight must not press at it again until its next full look (up to 2 s, a wasted cast).
        deaths: list[list[Any]] = r.get("deaths") or []
        for row in deaths:
            if len(row) >= 2 and isinstance(row[0], int) and row[0] < 0 and isinstance(row[1], (int, float)):
                self._note_downed([[row[0], 0]], row[1] / 1000.0)
        self._give_back_channel()       # (after the reports: one that has just come in says it was cast)
        self.read_sounds()

    def _silent_on_keys(self) -> set[str]:
        """The skills on our keys that the game casts without a cast report, which the bot may press - a
        skill kept out of fights too when a walk off from a boss raises it (Divine Protection)."""
        slots: dict[int, list[Skill]] = getattr(self, "slots", {})     # none before the keys were read
        flight = {name for name, _when in self.class_play.flight}
        return {x["name"] for row in slots.values() for x in row
                if x["name"] in self.class_play.sounds
                and (x.get("use") != "never" or (x["name"] in flight and self.use_of(x["name"]) != "never"))}

    def _listen_for_silent(self) -> None:
        """The run's connection listens for the sounds of our silent skills on keys (with the run's
        other sounds: listening.want), from the agent's newest sound on. An agent that can't (too old,
        no sound hook) leaves them as before, said once."""
        silent = sorted(self._silent_on_keys())
        self.hearing = False
        if not silent:
            return
        from . import listening
        from .botparts.parts import as_bot
        ids = ",".join(str(n) for n in sorted({self.class_play.sounds[name] for name in silent}))
        try:
            self.sound_cursor = sounds.events(self.b.a, 0)["now"]     # older sounds never count
            self.hearing = bool(listening.want(as_bot(self.b), "silent casts", ids).get("hooked"))
        except (AgentError, OSError, ValueError):
            self.hearing = False
        if not self.hearing:
            self._say(_("the game sends no cast report for {skills}, and its sounds can't be heard here (an "
                        "older agent?): the bot can't tell when they are cast", skills=", ".join(silent)))

    def silent(self, name: str) -> bool:
        """A skill the game casts without a cast report, which we confirm by its sound instead
        (classplay sounds). When the sounds can't be heard: as before, the report only."""
        return self.hearing and name in self.class_play.sounds

    def unconfirmable(self, name: str) -> bool:
        """A silent skill whose sound can't be heard here, and that isn't taken as cast either (classplay
        unheard): nothing would say a press of it went."""
        return name in self.class_play.sounds and not self.silent(name) and name not in self.class_play.unheard

    def read_sounds(self) -> None:
        """A silent skill we pressed is cast when the game plays its sound between our press and
        SOUND_WINDOW after it (the agent's `sounds`, this book's own cursor: the farm's out-of-range
        sound keeps its own). Only asked while such a press waits, so a fight without one costs no
        look; a press whose sound never came stops waiting soon after its window (SOUND_GIVE_UP)."""
        now = clock_for(self.b).time()
        waiting = {n: t for n, t in self.pending.items() if self.silent(n) and now - t <= SOUND_GIVE_UP}
        if not waiting:
            return
        try:
            batch = sounds.events(self.b.a, self.sound_cursor)
        except (AgentError, OSError, ValueError):
            return
        self.sound_cursor = batch["now"]
        for e in batch["events"]:
            # played at a place: someone else's (ours come at none: Priest, Sorceress)...
            away = abs(e["x"] or 0.0) >= SOUND_PLACE or abs(e["y"] or 0.0) >= SOUND_PLACE
            t = e["t"] / 1000.0
            for name, pressed_at in waiting.items():
                if away and name not in self.class_play.placed:
                    continue      # ... but for a skill heard where it lands, our own press alone tells
                if (self.class_play.sounds[name] == e["id"]
                        and pressed_at - SOUND_EARLY <= t <= pressed_at + SOUND_WINDOW):
                    self._fold_silent(name, t, (e["x"], e["y"]))
                    del waiting[name]
                    break

    def _fold_silent(self, name: str, t: float, at: tuple[float | None, float | None] = (None, None)) -> None:
        """One silent cast of ours, heard: what _fold_cast does for a reported one that hit
        nothing (its cooldown, the field log, the results), and for a skill inside the global
        cooldown the press confirmed (its sound comes about when a report would)."""
        info: Skill = self.skill(name) or {"name": name}
        self.pending.pop(name, None)
        target = self.pending_target.pop(name, None)
        if name not in self.class_play.releases and not info.get("no_gcd"):
            self.last_cast = max(self.last_cast, t)
            if self.last_press_skill == name and t >= self.last_press - SOUND_EARLY:
                self.press_confirmed = True       # (a late one mustn't pass for the next attack's cast)
        self.used[name] = t
        self.used[self.cd_group(info)] = t
        if self.ice is not None:
            self.ice.cast(info, [], t)
        self._record_cast(name, t, [], False, heard=at)
        # what it spent, as for a reported cast (Ignition: the fire elements are gone until the next
        # T-key reading; without it the bot still counted 3 and could press Ignition again for nothing)
        self._count_points(name, t, info, None)
        tally = getattr(self.b, "tally", None)
        if tally is not None and t >= getattr(tally, "started", 0.0):
            tally.combat.note_heard(name)
        if self.combos:
            self.combos.cast(name, t, target, False, None, info)

    def cast_since(self, name: str, since: float) -> bool:
        """The game cast this skill of ours at or after since (a report, or its sound)."""
        return self.used.get(name, 0.0) >= since

    def _note_swing(self, c: dict[str, Any], me_id: int | None) -> None:
        """A monster's cast that names us among whom it hit (a dodge too: it is still a swing) is
        one of its swings, for channel_safe."""
        caster = c.get("caster")
        if me_id is None or not isinstance(caster, int) or caster >= 0:
            return
        rows: list[list[Any]] = list(c.get("hits") or []) or list(c.get("targets") or [])
        if not any(row and row[0] == me_id for row in rows):
            return
        swings: dict[int, list[float]] = self.__dict__.setdefault("swings", {})
        seen = swings.setdefault(caster, [])
        t = c["t"] / 1000.0
        if seen and t <= seen[-1]:
            return
        seen.append(t)
        del seen[:-SWING_KEPT]
        if len(swings) > 50:
            newest = sorted(swings.items(), key=lambda kv: kv[1][-1])[-20:]
            self.swings = dict(newest)

    def swinging(self, now: float) -> list[int]:
        """The monsters that struck at us in the last SWING_SEEN seconds and are neither down nor
        held still (the Mage's freeze)."""
        swings: dict[int, list[float]] = self.__dict__.get("swings") or {}
        downed: dict[int, float] = self.__dict__.get("downed") or {}
        frozen: dict[int, float] = self.ice.frozen if self.ice is not None else {}
        return [mid for mid, seen in swings.items()
                if seen and now - seen[-1] <= SWING_SEEN and downed.get(mid, -1.0) < seen[-1]
                and frozen.get(mid, 0.0) <= now]

    def channel_safe(self, s: Skill, now: float) -> bool:
        """A channel pressed now ends before any monster that swung at us lately swings again
        (each monster's gap: the median of its own, else SWING_GAP). A monster gone down since its
        last swing doesn't count. A skill with no channel is always safe. The Mage's: never while a
        monster strikes at us, unless its Ice Shield holds the blows off (mage.MageIce.shielded)."""
        d = float(s.get("cast") or 0)
        if d <= 0:
            return True
        swings: dict[int, list[float]] = self.__dict__.get("swings") or {}
        downed: dict[int, float] = self.__dict__.get("downed") or {}
        frozen: dict[int, float] = self.ice.frozen if self.ice is not None else {}
        start = now + CHANNEL_START
        for mid, seen in swings.items():
            if not seen or now - seen[-1] > SWING_SEEN or downed.get(mid, -1.0) >= seen[-1]:
                continue
            if frozen.get(mid, 0.0) >= start + d:
                continue          # frozen until after the channel ends: it can't strike
            if self.ice is not None:
                return self.ice.shielded(now, start + d - now)
            gaps = sorted(b - a for a, b in zip(seen, seen[1:]) if b - a < 6)
            gap = max(SWING_GAP_MIN, gaps[len(gaps) // 2] if gaps else SWING_GAP)
            nxt = seen[-1] + gap
            if nxt <= start:
                nxt += math.ceil((start - nxt) / gap + 1e-9) * gap
            if nxt - start < d:
                return False
        return True

    def _note_downed(self, struck: list[list[Any]], t: float) -> None:
        """Monsters a report left at 0 HP, with when (downed: fighting.downed reads it). A dead one's
        freeze goes with it: the game gives its id to the next monster."""
        downed: dict[int, float] = self.__dict__.setdefault("downed", {})    # (a test's book made without __init__)
        for row in struck:
            if len(row) >= 2 and isinstance(row[0], int) and row[0] < 0 and row[1] == 0:
                if self.ice is not None:
                    self.ice.gone(row[0])
                self._close_wound(row[0])
                downed[row[0]] = max(t, downed.get(row[0], t))
        if len(downed) > 200:
            self.downed = dict(sorted(downed.items(), key=lambda kv: kv[1])[-100:])

    def forget_target(self, mid: int) -> None:
        """The monster is dead: a press at it the game never cast is no longer on its way, so the
        skill is free for the next one at once (pending holds a pressed skill back 1.5 s). Its marks
        went with it (sure_marks)."""
        self.death_seen = clock_for(self.b).time()
        self._close_wound(mid)
        last: dict[str, Any] | None = self.__dict__.get("last_target")
        if last is not None and last.get("id") == mid:
            self.last_look = self.last_target = None    # (a control kept for emergencies aims at no dead one)
        if self.last_gcd_target == mid:
            self.last_gcd_target = None
        for name in [n for n, t in self.pending_target.items() if t == mid]:
            self.pending.pop(name, None)
            self.pending_target.pop(name, None)

    # Notes by monster id (or target id) that a map change clears (tests/test_fight_memory.py).
    MAP_NOTES = ("downed", "swings", "landed", "dealt", "hit_by_us")

    def forget_the_map(self) -> None:
        """We are on another map: target ids mean other monsters here. What was noted against
        them goes - who is down, presses on their way to one, where our casts landed."""
        self.last_gcd_target = None
        self.burst_sent_at = None
        self.last_look = self.last_target = None    # (the old map's monsters: no trap or control at them)
        for note in self.MAP_NOTES:
            held: dict[Any, Any] | None = self.__dict__.get(note)
            if held:
                held.clear()
        if self.ice is not None:
            self.ice.forget_the_map()
        for name in [n for n, t in self.pending_target.items() if t is not None]:
            self.pending.pop(name, None)
            self.pending_target.pop(name, None)
        self._close_wound(None)

    def _close_wound(self, mid: int | None) -> None:
        """A dead monster's wound (combos: after_crit) is gone with it: the game gives its id to the next
        one. None: every one (another map)."""
        wounds: dict[int, float] | None = getattr(getattr(self, "combos", None), "wounds", None)
        if wounds is None:
            return
        if mid is None:
            wounds.clear()
        else:
            wounds.pop(mid, None)

    def _fold_cast(self, c: dict[str, Any], me_id: int | None) -> None:
        """One cast of ours: its timing, whom it hit, the points it spent or made, its cooldown."""
        name = re.sub(r"^Level \d+ ", "", c["skill"]).strip()
        t = c["t"] / 1000.0
        self._note_reported(name)
        # Result flag 8 was taken for a damage-over-time tick and 16 for a heal over time. But the game
        # marks with 8 the hit that LAYS a burn, a poison or a bleed: measured 2026-12-10 on an Elf's night
        # (the only report of 115 of 127 Pyroblasts, of every Blazing Storm, of the attack after Ignition:
        # one per press, a whole hit), and in every player's results against the fight's log - Corrosion
        # Spell, Incessant Pain, Mind Whip, Divine Fire, Slit Throat were counted by the results and missed
        # by the fight, at a cast's pace (the ticks themselves come as HP changes, op=42, never as rows).
        # Such a report answering our press is that cast (_answers_press); any other stays a tick.
        self._note_downed(c.get("targets") or [], t)
        raw: list[list[int]] = c.get("hits", [])
        direct = [hit for hit in raw if len(hit) >= 2 and not hit[1] & 24]
        if raw and not direct:
            if not self._answers_press(name, t):
                return
            direct = [hit for hit in raw if len(hit) >= 2 and not hit[1] & 16]
            if not direct:
                return
        info: Skill = next((x for pg in self.slots.values() for x in pg if x["name"] == name), {"name": name})
        self._time_cast(name, t, info, direct)
        self.pending.pop(name, None)
        target = self.pending_target.pop(name, None)
        # hit results (agent v28): [target, result, amount]; result & 7 == 5 is a critical hit
        hits = [h for h in direct if h[0] != me_id]
        crit = any(h[1] & 7 == combo_rules.CRIT for h in hits)
        touched = sum(1 for h in hits if h[1] & 7 != 2) if "hits" in c else None   # 2 = dodged
        hit_by_us: dict[int, float] = self.__dict__.setdefault("hit_by_us", {})   # (last_death: whose marks die)
        for h in hits:
            if h[1] & 7 != 2:
                hit_by_us[h[0]] = t
        if len(hit_by_us) > 200:
            self.__dict__["hit_by_us"] = dict(sorted(hit_by_us.items(), key=lambda kv: kv[1])[-100:])
        if target is None and hits:
            target = hits[0][0]
        if target is not None:
            self.landed[(name, target)] = t
            dealt: dict[tuple[str, int | None], int] = self.__dict__.setdefault("dealt", {})
            dealt[(name, target)] = sum(h[2] for h in hits if len(h) >= 3 and h[0] == target and h[1] & 7 != 2)
            if len(self.landed) > 200:      # targets long dead
                for k in sorted(self.landed, key=lambda k: self.landed[k])[:100]:
                    del self.landed[k]
                    dealt.pop(k, None)
        if self.ice is not None:
            self.ice.cast(info, [h for h in hits if h[1] & 7 != 2], t)
        self._record_cast(name, t, hits, crit)
        before = self.points(t) if t > self.pts_at else None
        if before is not None and info.get("combo_cost") and name in self.class_play.combo_least:
            # a "0-20 combos" skill that went with fewer took what there was, not its 20: the combos left
            # go by what it really took
            info = dict(info, combo_cost=min(int(info["combo_cost"]), before))
        self._count_points(name, t, info, touched, crit)
        self.used[name] = t
        if info.get("role") not in CALM_ROLES:
            self.casts_done += 1      # attacks: the no-damage check counts these
        self.used[self.cd_group(info)] = t
        self._tell_combos(name, t, target, crit, touched, info)    # (after the cooldown starts)
        if self.play is not None:
            self.play.cast(name, t, crit)

    def _note_reported(self, name: str) -> None:
        """The game does say this cast of a skill it was thought it might not (classplay unheard): from
        now on a press of it waits for its report, as any other."""
        if name in self.class_play.unheard:
            self.__dict__.setdefault("reported", set()).add(name)

    def _tell_combos(self, name: str, t: float, target: int | None, crit: bool, touched: int | None,
                     info: Skill) -> None:
        """The combos hear one of our casts, after its cooldown started (a critical hit may end it again:
        Wisdom, Divine Nova). A free channel cast, or newly freed, starts its count of tries again, and
        none is waiting to be given back any more."""
        if not self.combos:
            return
        free = self.available_to_channel_without_penalty
        self.combos.cast(name, t, target, crit, touched, info)
        if name in self.class_play.combo_channels or (not free and self.available_to_channel_without_penalty):
            self.channel_retries = 0
            self.channel_due = 0.0

    def _answers_press(self, name: str, t: float) -> bool:
        """Is a report of `name` whose hits all carry the burn mark (8) the answer to our press of it?
        Yes while that press waits for its report and the report comes soon after it: the burst, the
        confirmation window and the skill's channel (a channel reports when it ends). A press left
        waiting (refused, lost) can't take a much later report, and the report pops the press, so a
        cast is never counted twice."""
        sent = self.pending.get(name)
        if sent is None:
            return False
        x = self.skill(name) or {}
        return 0 <= t - sent <= BURST_MAX + PENDING_CAST_WINDOW + float(x.get("cast") or 0)

    def _record_cast(self, name: str, t: float, hits: list[list[int]], crit: bool,
                     heard: tuple[float | None, float | None] | None = None) -> None:
        """One cast of ours to the field log (kind "cast"): when (the game's time, in ms), how many
        hits and critical hits, the damage, the rage or combos before it (None: no fresh T-key
        reading), and for an Assassin whether Kidney Strike or Leap Gouge's critical hits, Piercing
        Shriek, and how many Relentless Slashes in a row were on. A player's log then tells what
        the texts can't: how often a skill really crits, what a cast does to the combos. Casts from
        before this book (the agent's backlog) are left out; the combos are None for a cast older
        than the last reading too: that reading already counts it, so it isn't "before"."""
        if t < self.born:
            return
        rec: dict[str, object] = {
            "kind": "cast", "who": getattr(self.b, "character", None), "ms": int(t * 1000), "skill": name,
            "crit": crit, "hits": len(hits), "crits": sum(1 for h in hits if h[1] & 7 == combo_rules.CRIT),
            "dmg": sum(h[2] for h in hits if len(h) >= 3), "points": self.points(t) if t > self.pts_at else None,
        }
        if self.play is not None:
            rec.update(boost=self.play.in_window(t), shriek=self.play.shriek_up(t), streak=self.play.streaking(t))
        predicted: dict[str, tuple[int, float]] = self.__dict__.get("predicted") or {}
        counted = predicted.pop(name, None)
        if counted is not None and 0 <= t - counted[1] <= PREDICTED_FOR:
            # an area skill: how many monsters the pick counted it would hit, beside how many it did
            rec["predicted"] = counted[0]
        if heard is not None:
            # no cast report: the sound the game played for it said it went off; where it was played
            # (0, 0 or None: no place - ours were so when measured; another player's would have one)
            rec["heard"] = list(heard)
        applog.field(rec)

    def note_points_read(self, n: int, at: float) -> None:
        """A new T-key reading (rage, marks, combos) to the field log (kind "points"), and to the Mage's
        ice (its spikes)."""
        applog.field({"kind": "points", "who": getattr(self.b, "character", None), "ms": int(at * 1000), "n": n})
        if self.ice is not None:
            self.ice.read(n)

    def _time_cast(self, name: str, t: float, info: Skill, direct: Sequence[Sequence[int]] = ()) -> None:
        """The global cooldown measured from the gaps between our casts, and the press confirmed."""
        if name in self.class_play.releases or info.get("no_gcd"):
            # Ignition, Cold Winter, Summon Spirit...: outside the global cooldown, so their
            # report can neither confirm another attack's press nor time the cooldown.
            return
        prev = self.last_gcd_cast
        aimed = self.pending_target.get(name)
        hit = aimed if aimed is not None and any(row[0] == aimed for row in direct) else None
        # a skill outside the global cooldown (Ignition) neither starts nor measures it
        if prev and not (self.combos and self.combos.odd_gap(*prev)):
            self.gaps = (self.gaps + [t - prev[1]])[-30:]
            self._note_paced_gap(name, t, info, prev[1], hit)
        self.last_gcd_target = hit
        self.last_gcd_cast = (name, t)
        self.last_cast = t
        if t >= self.last_press - 0.05:
            # (a channelled skill's report waits for its channel, which a talent may make shorter than 1 s)
            if not self.press_confirmed and t - self.last_press < 1.0 and not info.get("cast"):
                # press to cast report: a trip there and back, so the next press can go early by it
                trips: list[float] = getattr(self, "trips", [])
                self.trips = (trips + [t - self.last_press])[-15:]
            self.press_confirmed = True

    def _note_paced_gap(self, name: str, t: float, info: Skill, prior: float, target: int | None) -> None:
        """Use a timely attempt on the same target to estimate an active rotation's cadence."""
        if self.paced_gaps is None or target is None or target != self.last_gcd_target or info.get("cast"):
            return
        sent = self.pending.get(name)
        if sent is None:
            return
        if sent == self.last_press and self.burst_sent_at is not None:
            sent = max(sent, self.burst_sent_at)
        if not prior <= sent <= t or t - sent > BURST_MAX:
            return
        factor = self.combos.gcd_factor(sent) if self.combos else 1.0
        if sent > prior + self.gcd() * factor + SLOT_GAP:
            return  # the bot itself waited before it started trying; this gap cannot train it
        self.paced_gaps = (self.paced_gaps + [t - prior])[-30:]

    def note_first_burst_send(self, now: float) -> None:
        """Record an upper bound on the first key dispatch, after input readiness and slot switching."""
        if not self.press_confirmed:
            self.burst_sent_at = now

    def _count_points(self, name: str, t: float, info: Skill, touched: int | None, crit: bool = False) -> None:
        """Rage, marks, fire elements or combos the cast spent or made since the last reading."""
        releases: list[combo_rules.Rule] = self.combos.of("release") if self.combos else []
        builder = next((r for r in releases if name in r["release"][1]), None)
        if self.pts is not None and t > self.pts_at:
            if name in self.class_play.mark_shots or any(name == r["release"][0] for r in releases):
                self.pts_delta = -self.pts          # "the marks disappear after the attack"
            elif builder is not None:              # fire elements, up to the rule's cap
                cap = int(builder.get("cap", combo_rules.RELEASE_CAP))
                self.pts_delta = min(cap - self.pts, self.pts_delta + (touched or 1))
            elif self.play is not None:
                self.pts_delta += self.play.combos_after(name, crit, int(info.get("combo_cost") or 0))
            else:
                self.pts_delta += int(info.get("rage_gain") or 0) - int(self.cost(info) or 0)

    @staticmethod
    def debuff_worth(s: Skill, hp_share: float) -> int:
        """Debuffs that make the target take more damage always pay on a long fight; one that only
        blunts the target's attack (accuracy) pays when it is hurting us; the rest (more bleeding
        damage with no bleed of our own...) we leave."""
        t = s.get("text", "").lower()
        if re.search(r"more damage|more magic damage|physical defense|toughness|critical hit resist|dodge", t):
            return 2
        if "accuracy" in t and hp_share < 70:
            return 1
        return 0

    @staticmethod
    def duration(x: Skill) -> float | None:
        """How long a buff lasts, from its text ("for 2 minutes", "for 10 seconds"), or None."""
        m = re.search(r"for (\d+(?:\.\d+)?) (second|minute)", x.get("text", ""), re.I)
        if not m:
            return None
        return float(m.group(1)) * (60 if m.group(2).lower() == "minute" else 1)

    @classmethod
    def long_buff(cls, x: Skill) -> bool:
        """A buff worth keeping up all the time (Strong-Arm Aura, Battle Cry, Requiem...): a party
        or self buff of a minute or more that isn't a totem."""
        d = cls.duration(x)
        return (x.get("role") in ("party_buff", "self_buff") and d is not None and d >= LONG_BUFF
                and "totem" not in x.get("text", "").lower())

    @classmethod
    def fight_buff(cls, x: Skill) -> bool:
        """A short buff for a hard fight (Bull's Eye, Scorch, Cold Winter, Winter Horn): one that
        only helps us, so not one that also lowers our defence (Reckless)."""
        d = cls.duration(x)
        t = x.get("text", "").lower()
        return (x.get("role") in ("party_buff", "self_buff") and d is not None and d < LONG_BUFF
                and "totem" not in t and not re.search(r"reduce \d+% defen", t))

    @staticmethod
    def self_dispel(x: Skill) -> bool:
        """A dispel that takes a debuff off us: Holy Light, Soul Purify, Purification, Dispel Magic,
        and the Priest's Group Dispel (up to 5 allies, ourselves with them)."""
        return x.get("role") == "dispel" and bool(re.search(r"from (1 ally|up to \d+ allies)", x.get("text", "")))

    def support_skills(self, urgent: bool = False) -> list[Skill]:
        """[(skill, page)] on our keys that heal, buff, dispel or shield us, that the player lets
        the bot press (urgent: the ones kept for emergencies too)."""
        return [dict(x, page=pg) for pg, row in self.slots.items() for x in row
                if x.get("role") in SELF_ROLES and x["name"] not in self.class_play.releases and self.allowed(x, urgent)]

    @staticmethod
    def quick_heal(x: Skill) -> bool:
        """Single target, no channelling, no cooldown: Healing Wave, Heal, Recover."""
        return x.get("role") == "heal" and x.get("targets") == 1 and not x.get("cast") and not x.get("cd")

    @staticmethod
    def big_heal(x: Skill) -> bool:
        """A heal for when it's going badly, cast at once (a channelled one is broken by every hit):
        the Sorceress' totems (Healing Fountain, Healing Tide), the Priest's Light of Miracles."""
        t = x.get("text", "").lower()
        return (x.get("role") == "heal" and not x.get("cast")
                and ("totem" in t or (x.get("targets") or 0) != 1))

    @staticmethod
    def shield(x: Skill) -> str | None:
        """A skill that takes damage off us: "reduce N% damage taken", a shield that absorbs, an
        immunity. "stops"' says what it costs: "attack" (Turtle Guardian), "move" (Ice Barrier,
        Soul of Redemption) or None (Formless, Ignore the Pain, Summon Spirit, Ice Shield...).
        Skills that only cure one effect (Elven Ascension) aren't shields."""
        t = x.get("text", "").lower()
        if x.get("role") != "defensive" or not re.search(r"reduc(e|ing) \d+% (of )?(all |physical |magic )?damage|absorbs|"
                                                          r"immune to all damage|be attacked", t):
            return None
        if "cannot move" in t or "cannot attack, move" in t or "cannot be targeted" in t:
            return "move"
        if "cannot attack" in t:
            return "attack"
        return "free"

    def emergency(self, me: dict[str, Any], now: float, fighting: bool = False) -> Press | None:
        """(key, name) for a bad moment - HP under emergency_below, or a pack on us with HP going -
        else None: first a shield that doesn't stop us fighting (Formless...), then a big heal
        (a totem, Light of Miracles). Under 30% HP a shield that stops attacks is fine too
        (Turtle Guardian); one that stops us moving only as the last thing, under 25%. Out of a fight
        (fighting False and the bot not in one) only while something is at us (under_attack)."""
        p = self.b.p
        share = hp_pct(me)
        hitting = len(self.b.attackers()) if share < 75 else 0
        bad = share < p.get("emergency_below", 50) or (hitting >= 3 and share < 75)
        if not bad:
            return None
        if not (fighting or getattr(self.b, "in_fight", False)) and not self.under_attack(
                now, hitting if share < 75 else None):
            # low HP with nothing at us (after a fight, back from a respawn, on a walk): potions and the
            # quick heal will do; a shield or a big heal of minutes would be gone for the next bad moment
            return None
        mine = self.support_skills(urgent=True)
        ok_kinds = {"free"} | ({"attack"} if share < 30 else set[str]()) | ({"move"} if share < 25 else set[str]())
        # (a shield taken as cast and never heard of, our HP falling since: it may not be on us)
        ready = [x for x in mine if self.shield(x) in ok_kinds and not self.too_early(x, now)
                 and (self.ready(x, now) or (self.in_doubt(x["name"], now) and self._hurt_since(x["name"], me)))]
        # a shield against magic damage only (the Assassin's Shadow Cloak) helps only if the blows are
        # magic, which the bot can't tell: after the other shields and the big heals
        shields = [x for x in ready if not self.magic_only(x)]
        if shields:
            # (one surely ready goes before one in doubt, which the game may only refuse)
            x = max(shields, key=lambda x: (self.ready(x, now), self.shield(x) == "free", x.get("cd") or 0))
            if x.get("no_gcd") or not self.gcd_wait(now):
                return self.press_support(x, now)
        big = [x for x in mine if self.big_heal(x) and self.ready(x, now)]
        if big and not self.gcd_wait(now):
            x = min(big, key=lambda x: x.get("cd") or 0)
            return self.press_support(x, now)
        magic = [x for x in ready if self.magic_only(x)]
        if magic:
            x = max(magic, key=lambda x: (self.shield(x) == "free", x.get("cd") or 0))
            if x.get("no_gcd") or not self.gcd_wait(now):
                return self.press_support(x, now)
        return self.emergency_control(now)

    def stand_shield(self, me: dict[str, Any], now: float) -> Skill | None:
        """The class's shield to raise as we stop to stand against a boss that keeps up with us
        (engine/bossrange): one that stops neither our attacks nor our walking, the one the class
        raises walking off from a boss first, then the longest cooldown. None when that one is on us
        already (or pressed a moment ago), or none can be raised. Never one the player set to Never;
        one kept for emergencies only at low HP."""
        flight = {name for name, _when in self.class_play.flight}
        up = self.page()
        mine = [dict(x, page=pg) for pg in (up, 1 - up) for x in self.slots.get(pg, []) if self.shield(x) == "free"]
        mine.sort(key=lambda x: (self.magic_only(x), x["name"] not in flight, -float(x.get("cd") or 0.0)))
        for x in mine:
            name = x["name"]
            if (now - self.pending.get(name, -math.inf) < PENDING_CAST_WINDOW
                    or now - self.used.get(name, -math.inf) < (self.duration(x) or 0.0)):
                return None
            use = self.use_of(name)
            if use != "never" and (use != "emergency" or self.low_hp(me)) and self.ready(x, now) \
                    and self.affordable(x, now):
                return x
        return None

    def under_attack(self, now: float, hitting: int | None = None) -> bool:
        """Something is at us now: a monster striking, or our HP fell in the last seconds (a burn, a poison,
        a blow the cast reports missed)."""
        if hitting is None:
            hitting = len(self.b.attackers())
        return hitting > 0 or now - float(getattr(self.b, "last_attacked", 0.0) or 0.0) < UNDER_ATTACK

    @staticmethod
    def magic_only(x: Skill) -> bool:
        """A shield that takes off magic damage only ("reduce 50% magic damage taken": Shadow Cloak)."""
        t = x.get("text", "").lower()
        return bool(re.search(r"reduc(e|ing) \d+% (of )?magic damage", t)) and not re.search(
            r"reduc(e|ing) \d+% (of )?(all |physical )?damage", t)

    @staticmethod
    def trap(x: Skill) -> bool:
        """A skill put down at our own feet (the Hunter's Tar Trap and Vine Trap: seen in game)."""
        return "place a trap" in x.get("text", "").lower()

    def emergency_control(self, now: float) -> Press | None:
        """A control skill the PLAYER set to "emergency" (skill_use): emergency() only had shields
        and heals, so a Tar Trap kept for a bad moment was never put down (a Hunter's week, 14
        deaths). A trap when a monster striking at us stands within its radius; any other on the
        fight's target when it is within the skill's range. Never one the class profile or the
        player leaves to the bot ("auto"): the bot keeps control skills out of farming."""
        look = self.fresh_look(now)
        target: dict[str, Any] | None = self.__dict__.get("last_target")
        if look is None:
            return None           # no fight under way: between fights there is no one to aim at
        me = look["self"]
        for pg, row in self.slots.items():
            for x in row:
                if x.get("role") != "control" or x.get("use") != "emergency":
                    continue
                name = x["name"]
                if (not self.ready(x, now) or not self.affordable(x, now)
                        or now - self.buff_tried.get(name, 0) < BUFF_RETRY
                        or (not x.get("no_gcd") and self.gcd_wait(now))
                        or self.unconfirmable(name)                                     # never confirmed: no spam
                        or (x.get("cast") and (self.on_the_move or not self.channel_safe(x, now)))
                        or self._swing_breaks(x, now)):
                    continue
                if self.trap(x):
                    if not self.strikers_within(float(x.get("range") or 0) + NEAR_SLACK):
                        continue
                elif target is None or not self._aim_alive(target, look, now) or not self.reaches(
                        x, math.hypot(target["x"] - me["x"], target["y"] - me["y"])):
                    continue
                if not self.bring(pg):
                    continue
                self.buff_tried[name] = now
                self.pressed(x, now)
                # the stationary key: a trap goes down where we stand, and the rest is within reach
                # already, so no walk to the target (a follow attack's plain key would walk)
                key: str = x.get("still") or x["key"]
                return key, name
        return None

    def tell_missing(self, learned: set[str]) -> None:
        """Name, once, the class's own heal, dispel, long buffs and free buffs (Cold Winter) we have
        learned but put on no key, and what the class profile wants on a key beside skills that are
        (wants_on_keys: Ignition beside Pyroblast): the bot can only press what is on a key (either
        page, any key the player chose)."""
        keyed = {x["name"] for row in self.slots.values() for x in row if x.get("use") != "never"}   # pressable
        on = keyed | set(getattr(self, "page_two", ()))
        info = {x["name"]: x for x in knowledge().get(self.cls or "", [])}
        want: list[str] = []
        for name in sorted(learned - on):
            if self.use_of(name) == "never":
                continue          # the player doesn't want it used: not missing
            x: dict[str, Any] = info.get(name) or {}
            needs = dict(self.class_play.wants_on_keys).get(name)
            if (self.quick_heal(x) or self.big_heal(x) or self.shield(x) or self.self_dispel(x) or self.long_buff(x)
                    or self.free_buff(x) or (needs is not None and keyed & set(needs))):
                want.append(name)
        before_a_teleport = self._teleport_shields(learned)
        shields = [name for name in want if name in before_a_teleport]
        want = [name for name in want if name not in before_a_teleport]
        if want:
            self._say(_("learned but on no skill key, so never used: {skills} - put them on a key "
                        "(Ctrl+Alt+key in the skills panel)", skills=", ".join(want)), speak=True)
        if shields:
            self._say(_("learned but on no skill key, so only used before a teleport: {skills} - put them on a "
                        "key to use them in fights too (Ctrl+Alt+key in the skills panel)",
                        skills=", ".join(shields)), speak=True)
        self._tell_unkeyed_flight(learned, want + shields)

    def _tell_unkeyed_flight(self, learned: set[str], named: list[str]) -> None:
        """The class's flee skills (classplay flight: Invisibility, Escape, Divine Protection, Shadow
        Steps...) learned but on no key, beyond those already named above: said once a run, while "Keep
        away from bosses" has us walk off from bosses and the bot picks skills at all."""
        p = self.b.p
        if getattr(self, "quiet", False) or not p.get("boss_distance", 40) or not p.get("smart_skills", True):
            return
        on = {x["name"] for row in self.slots.values() for x in row} | set(getattr(self, "page_two", ()))
        told: set[str] = self.b.__dict__.setdefault("flight_unkeyed_told", set())
        new = [name for name, _when in self.class_play.flight
               if name in learned - on - told and name not in named and self.use_of(name) != "never"]
        if new:
            told.update(new)
            self.b.log(_("learned but on no skill key, so not used when walking off from a boss: {skills} - put them "
                         "on a key (Ctrl+Alt+key in the skills panel)", skills=", ".join(new)), speak=True)

    def _teleport_shields(self, learned: set[str]) -> set[str]:
        """The class's shields a learned teleport casts from the skills panel when they are on no key
        (engine/teleshield.py): used all the same, unless kept for emergencies."""
        from . import teleskill
        if not teleskill.skills_allowed(self.b.p):
            return set()
        return {shield for skill, shield in teleskill.SHIELDS.items()
                if skill in learned and self.use_of(shield) != "emergency"}

    def _say(self, line: str, speak: bool = False) -> None:
        """What reading the skills tells the player: nothing from a quiet book, and nothing the reading
        before this one said already (a book read again after a pause)."""
        self.told = self.told | {line}
        if not getattr(self, "quiet", False) and line not in self.told_before:
            self.b.log(line, speak=speak)

    def press_support(self, x: Skill, now: float, *, by_keys: bool = False,
                      repeated: bool = False) -> Press | None:
        """Get the page (bring) and record the press; the stationary key for a skill aimed at us. by_keys:
        the press goes by the keyboard (a Shift cast), which casts what the page that is up holds.
        repeated: the caller presses it again until the game casts it (pressed)."""
        ready = (self.page() == x["page"] or self.flip_to(x["page"])) if by_keys else self.bring(x["page"])
        if not ready:
            return None
        self.pressed(x, now, repeated=repeated)
        return x.get("still") or x["key"], x["name"]

    def dispel_now(self, me: dict[str, Any], now: float) -> Press | None:
        """(key, name) of our dispel when the game says a debuff is on us (the own-HP key's answer
        carries how many), else None. The cheapest that is ready: Holy Light before Group Dispel,
        which costs ten times the mana and so goes only while Holy Light cools down or is on no
        key. If a dispel didn't lower the count, that debuff isn't one ours removes (poison, say):
        not again until the count changes."""
        if not self.b.p.get("use_dispel", True):
            return None
        v: dict[str, Any] = me.get("vitals") or {}
        if "debuffs" not in v or v.get("age_ms", 1e9) > 15000:
            return None
        n, read_at = v["debuffs"], now - v["age_ms"] / 1000.0
        if self.dispel_try and read_at > self.dispel_try[0] + 1.5:
            if n >= self.dispel_try[1] and n > 0:
                self.no_dispel = n
            self.dispel_try = None
        if n == 0:
            self.no_dispel = None     # all gone: the next debuff gets a try
        if n <= 0 or n == self.no_dispel or self.dispel_try:
            return None
        cands = [x for x in self.support_skills() if self.self_dispel(x) and self.ready(x, now)]
        if not cands:
            return None
        x = min(cands, key=lambda x: (x.get("mana_pct") or 99, x.get("cd") or 0))
        self.dispel_try = (now, n)
        press = self.press_support(x, now, by_keys=True)
        return press and (self.self_key(x), press[1])

    @staticmethod
    def self_key(x: Skill) -> str:
        """Shift + the skill's key: the game's cast-on-yourself key (config/input.ini,
        W_SELF_ATTACKn = SHIFT+W_ATTACKn). Every dispel for one ally also removes a buff "from 1
        enemy", and the plain key (and Alt + key) picks the enemy whenever one is selected - in
        every fight. Live on Flaming Mountain, 2026-11-10: with a monster selected the plain key
        cast Soul Purify at the monster three times out of three and the debuff stayed; Shift +
        key landed on us twice out of twice and it was gone in 1.2 s. With no monster selected
        both land on us."""
        return "shift+" + x["key"].rpartition("+")[2]

    def buff_now(self, me: dict[str, Any], now: float, fight: tuple[bool, int] | None = None) -> Press | None:
        """(key, name) of a buff to put up now, else None. Long buffs are kept up all the time:
        again when their time is up, or sooner when the game's buff count says one is gone. Short
        ones only at the start of a hard fight (fight = (big target, pack size))."""
        if not self.b.p.get("use_buffs", True):
            return None
        if getattr(self.b, "following", None) and not getattr(self.b, "follow_buffs", False):
            return None           # following someone: buffs only after their `buff` message
        if fight is None and not buffs_between_fights(self.b):
            # Not where fights follow (on the way somewhere, a tool at an NPC, the end of a run...):
            # a buff put up now runs out before any farming, and on a Swift beast it can't even be
            # cast. A fight on the way still gets its buffs from the skill picker (fight is given there).
            return None
        v: dict[str, Any] = me.get("vitals") or {}
        fresh = "buffs" in v and v.get("age_ms", 1e9) < 15000
        read_at = now - v.get("age_ms", 0) / 1000.0
        for x in self.support_skills():
            name = x["name"]
            if (not self.ready(x, now) or now - self.buff_tried.get(name, 0) < BUFF_RETRY
                    or not self.affordable(x, now) or self.too_early(x, now)):
                continue
            last = self.used.get(name, 0)
            if not fight and self.buff_tried.get(name, 0) > last + 0.5:
                continue              # the last press wasn't cast (rage, combos): try in a fight
            if self.long_buff(x):
                up = now - last < (self.duration(x) or 0) - 3
                if up and fresh and v["buffs"] == 0 and read_at > last + 2:
                    up = False        # the game says no buff is on us: it was stripped or ran out
                if up:
                    continue
            elif self.fight_buff(x):
                if not fight or not (fight[0] or fight[1] >= 3) or now - last < (self.duration(x) or 0):
                    continue
            else:
                continue
            if fight is None and self._in_town(me):
                return None           # a town (a boss waited out there): nothing to fight before it runs out
            self.buff_tried[name] = now
            return self.press_support(x, now)
        return None

    def _in_town(self, me: dict[str, Any]) -> bool:
        """Standing in a town (its safe zone): asked only when a buff is about to go up between fights."""
        map_id = getattr(self.b, "map_id", None)
        if map_id is None or "x" not in me or "y" not in me:
            return False
        return atlas.in_town(map_id(), float(me["x"]), float(me["y"]))

    @classmethod
    def free_buff(cls, x: Skill) -> bool:
        """A short buff for our own attacks outside the global cooldown (Cold Winter +20% attack
        speed, Scorch +50% critical hit): a press costs no attack, so it goes in every fight."""
        return bool(x.get("no_gcd")) and x.get("role") == "self_buff" and cls.fight_buff(x)

    @classmethod
    def free_guard(cls, x: Skill) -> bool:
        """Less damage taken for a while, outside the global cooldown and without stopping us
        (Concentrated Will -20%, Summon Spirit -30%, 15 s each)."""
        return (bool(x.get("no_gcd")) and x.get("role") == "defensive" and cls.shield(x) == "free"
                and cls.duration(x) is not None)

    def free_press(self, me: dict[str, Any], now: float) -> Press | None:
        """In a fight, while the global cooldown runs: a free buff whenever it is ready, a free
        guard whenever a monster is striking us and we have lost HP. None of these takes an
        attack's place (game text: "not affected by global CD"), and each costs 1% mana, so
        before 2026-11-17 they waited for a big target, a pack or an emergency and were never
        cast in any recorded night. Skills set to Never or emergency-only stay out (support_skills)."""
        if not self.b.p.get("use_buffs", True):
            return None
        if self.ice is not None and self.ice.channel_left(now):
            return None           # (an arrow is being channelled: another skill may cut it short)
        hurt = hp_pct(me) < FREE_GUARD_BELOW
        for x in self.support_skills():
            name = x["name"]
            if x.get("rule") is not None:
                continue          # its class profile says when (class_press)
            if not (self.free_buff(x) or (self.free_guard(x) and hurt)):
                continue
            if (not self.ready(x, now) or now - self.buff_tried.get(name, 0) < BUFF_RETRY
                    or not self.affordable(x, now)):
                continue
            if now - self.used.get(name, 0) < (self.duration(x) or 0):
                continue          # still on us
            if self.free_guard(x) and not self.b.attackers():
                continue
            self.buff_tried[name] = now
            return self.press_support(x, now)
        return None

    @staticmethod
    def speed_skill(x: Skill) -> bool:
        """More movement speed for a while (Wind Step, Swallow Dance, Haste, Shadow Steps), not a
        jump (Escape)."""
        t = x.get("text", "").lower()
        return x.get("role") == "mobility" and "movement speed" in t and "jump" not in t

    def speed_now(self, now: float) -> Press | None:
        """(key, name) of a ready speed skill for a long walk on foot, else None. Never pressed by
        any of our characters in any recording (2026-11-15): the picker never offers mobility
        skills. The fastest one that is up; skills set to Never or emergency-only stay out. Waits
        for no global cooldown: if one still runs, the walk just starts without it."""
        if not self.ok or self.gcd_wait(now):
            return None
        self.read_sounds()        # (a silent one pressed a moment ago: its sound may be in by now)
        cands = [dict(x, page=pg) for pg, row in self.slots.items() for x in row
                 if self.speed_skill(x) and self.allowed(x)]
        cands = [x for x in cands if self.ready(x, now) and self.affordable(x, now)
                 and now - self.buff_tried.get(x["name"], 0) >= BUFF_RETRY / 2]
        if not cands:
            return None
        x = max(cands, key=lambda x: (speed_share(x), self.duration(x) or 0))
        self.buff_tried[x["name"]] = now
        return self.press_support(x, now)

    def hear_press(self, name: str) -> None:
        """A silent skill just pressed outside a fight's look (the Assassin's Shadow Steps on a walk): read
        its sound now. The sounds were read only with the casts, in fights: a Shadow Steps pressed on a walk
        was never seen to go, so its cooldown was never started and it was pressed again every 10 s (19 of
        a night's 47 presses fell in its cooldown)."""
        if not self.silent(name):
            return
        sleep: Callable[[float], None] | None = getattr(self.b, "sleep", None)
        if sleep is not None:
            sleep(HEARD_WAIT)
        self.read_sounds()

    @staticmethod
    def leap_skill(x: Skill) -> bool:
        """A jump to the target with no channel (Leap Slash): the way to reach a monster a few
        steps past melee reach. Not Leap Gouge (a 2.5 s channel: needs a recorded Assassin first)."""
        return (x.get("role") == "engage" and not x.get("cast")
                and "jump to the target" in x.get("text", "").lower())

    @staticmethod
    def gouge_skill(x: Skill) -> bool:
        """A channelled teleport to the target (Leap Gouge): a leap too, but a hit breaks it."""
        return (x.get("role") == "engage" and bool(x.get("cast"))
                and "teleport to the target" in x.get("text", "").lower())

    def calm(self, now: float) -> bool:
        """Nothing is striking at us: a channel started now isn't broken (a hit breaks it)."""
        return not self.swinging(now) and not self.b.attackers()

    def leap_for(self, dist: float, now: float) -> Skill | None:
        """The ready leap that reaches a monster `dist` yards off (straight line), else None (Phase
        1b item 5). The picker only ever used Leap Slash with the Powerful Leap Attack talent, and
        then in reach; without it the skill was never pressed at all. Skills set to Never or
        emergency-only stay out; no press while the global cooldown runs."""
        if not self.ok or self.gcd_wait(now):
            return None
        cands = [dict(x, page=pg) for pg, row in self.slots.items() for x in row
                 if self.leap_skill(x) and self.allowed(x) and float(x.get("range") or 0) - LEAP_MARGIN >= dist]
        if dist >= assassin.LEAP_FROM and not self.on_the_move:
            gouges = [dict(x, page=pg) for pg, row in self.slots.items() for x in row
                      if self.gouge_skill(x) and self.allowed(x) and float(x.get("range") or 0) - LEAP_MARGIN >= dist
                      and self.ready(x, now) and self.affordable(x, now)]
            pays = self.play is None or self.play.window_pays(now)
            if gouges and pays and self.calm(now):     # (who strikes at us: read only for a gouge that is up)
                cands += gouges
        cands = [x for x in cands if self.ready(x, now) and self.affordable(x, now)]
        return max(cands, key=lambda x: float(x.get("range") or 0)) if cands else None

    @staticmethod
    def jump_back_skill(x: Skill) -> bool:
        """A jump backward (the Hunter's Escape): 12 tiles straight away from the selected target, and
        only with one selected (seen in game: jump_landing)."""
        return x.get("role") == "mobility" and "jump backward" in x.get("text", "").lower()

    def jump_back_for(self, now: float) -> Skill | None:
        """A ready jump backward the player lets the bot use outside emergencies, else None. It is
        free of the global cooldown, so none is waited for."""
        if not self.ok:
            return None
        cands = [dict(x, page=pg) for pg, row in self.slots.items() for x in row
                 if self.jump_back_skill(x) and self.allowed(x)]
        cands = [x for x in cands if self.ready(x, now) and self.affordable(x, now)]
        return cands[0] if cands else None

    def press_leap(self, x: Skill, now: float) -> Press | None:
        """Get the leap's page (bring) and record the press: (key, name), or None."""
        if not self.bring(x["page"]):
            return None
        self.pressed(x, now)
        return x["key"], x["name"]

    def support(self, me: dict[str, Any], now: float, fight: tuple[bool, int] | None = None) -> Press | str | None:
        """What to press for ourselves before attacking: heal, dispel, then buffs. (key, name),
        "wait" while the global cooldown runs, or None."""
        if not self.ok:
            return None
        urgent = self.emergency(me, now, fighting=fight is not None)
        if urgent:
            return urgent
        heal = self.heal_now(me, now)
        if heal:
            return heal
        if not (any(x.get("role") in ("dispel", "party_buff", "self_buff") or (fight and self.class_pressed(x))
                    for x in self.support_skills())
                # a skill the class profile presses itself may be no support skill (the Hunter's Vine Trap,
                # a control skill): without a buff on the keys, it never got this far
                or (fight and any(self.class_pressed(x) and self.allowed(x) for row in self.slots.values() for x in row))):
            return None
        if self.gcd_wait(now):
            return "wait"
        return self.dispel_now(me, now) or self.class_press(me, now, fight) or self.buff_now(me, now, fight)

    def _not_yet(self, x: Skill, now: float) -> bool:
        """The class profile's press of x waits: sent once now it would go unheard (too_early), or we are
        in a dungeon and it is kept for a hard fight there (spare_inside: buff_now has it)."""
        return self.too_early(x, now) or (x["name"] in self.class_play.spare_inside and self._inside())

    def _inside(self) -> bool:
        """In a dungeon: a dungeon run, or farming on a dungeon's map."""
        if getattr(self.b, "in_instance", False):
            return True
        map_id: Callable[[], int | None] | None = getattr(self.b, "map_id", None)
        if map_id is None:
            return False
        from . import xpcard
        return xpcard.dungeon_map(map_id())

    @staticmethod
    def class_pressed(x: Skill) -> bool:
        """The class profile presses this one itself in a fight (classplay PRESSED)."""
        rule: classplay.Use | None = x.get("rule")
        return rule is not None and rule.kind in classplay.PRESSED

    def move_guard(self, me: dict[str, Any], now: float) -> Press | None:
        """On a walk in a fight (engine/bossrange), the class profile's own shields (Magic Shield, Lava
        Armor, Concentrated Will...): they go up as they would if we stood."""
        free = self.class_press(me, now, (True, 0), free=True, shields=True)
        if free or self.gcd_wait(now):
            return free
        return self.class_press(me, now, (True, 0), shields=True)

    def class_press(self, me: dict[str, Any], now: float, fight: tuple[bool, int] | None,
                    free: bool = False, shields: bool = False) -> Press | None:
        """In a fight, the class profile's own presses for us (classplay): every_fight whenever it is
        ready, struck once a monster strikes at us, struck_hurt only under its HP mark or with its
        pack striking and HP under PACK_HURT, last_resort only under its HP mark. Not while it is still on us (its text's
        time), and like every buff: ready, affordable, not again within BUFF_RETRY of a press the
        game didn't cast, use_buffs on, and not while following someone (buffs then wait for their
        message). free: the global cooldown's wait, for the skills outside it (Scorch, Concentrated
        Will: they cost no attack); else the others, between two attacks. shields: only those, on a
        walk too (move_guard)."""
        if fight is None or not self.b.p.get("use_buffs", True):
            return None
        # between two attacks: not on a shot on the way (the fight itself puts them up), nor while
        # following someone (buffs wait for their message); a free one costs no attack, so it goes
        # anyway, as the general free buff always did
        if not free and ((self.on_the_move and not (shields or self.moving_fight))
                         or (getattr(self.b, "following", None) and not getattr(self.b, "follow_buffs", False))):
            return None
        striking: int | None = None
        # (any role: a trap is a control skill, not one of the support skills)
        mine = [dict(x, page=pg) for pg, row in self.slots.items() for x in row
                if self.class_pressed(x) and x["name"] not in self.class_play.releases and self.allowed(x)
                and (not shields or self.shield(x))]
        # (a stable sort: key order next; a shield kept up in every fight, the Mage's, before the other buffs)
        mine.sort(key=lambda x: (classplay.PRESSED.index(x["rule"].kind),
                                 not (x["rule"].kind == "every_fight" and self.shield(x))))
        for x in mine:
            name, rule = x["name"], x["rule"]
            if bool(x.get("no_gcd")) != free or (x.get("cast") and self.on_the_move):
                continue          # (each in its own window; a channel breaks as we walk on)
            if self.unconfirmable(name) and not free:
                continue          # its sound can't be heard: each press would be a lost burst
            if (not self.ready(x, now) or now - self.buff_tried.get(name, 0) < BUFF_RETRY
                    or not self.affordable(x, now) or now - self.used.get(name, 0) < (self.duration(x) or 0)
                    or self._not_yet(x, now)):
                continue
            if rule.kind == "last_resort":
                if hp_pct(me) >= rule.below:
                    continue
            elif rule.kind == "struck_near":
                if hp_pct(me) >= rule.below or not self.strikers_within(float(x.get("range") or 0) + NEAR_SLACK):
                    continue
            elif rule.kind != "every_fight":
                if striking is None:
                    striking = len(self.b.attackers())
                if not striking:
                    continue
                hp = hp_pct(me)
                if rule.kind == "struck_hurt" and hp >= rule.below and (striking < rule.pack
                                                                         or hp >= classplay.PACK_HURT):
                    continue
            self.buff_tried[name] = now
            return self.press_support(x, now)
        return None

    def _aim_alive(self, target: dict[str, Any] | None, look: dict[str, Any], now: float) -> bool:
        """The fight's target is still the one the game aims at (target_id), alive in the look and
        not reported dead since: a control pressed now goes to it, not to whatever comes next."""
        if target is None or target.get("id") != self.target_id:
            return False
        seen = next((e for e in look.get("entities", ()) if e.get("id") == target.get("id")), None)
        downed: dict[int, float] = self.__dict__.get("downed") or {}
        # (a death reported lately: the game gives a dead monster's id to the next one, so not an old one)
        return seen is not None and (seen.get("hp") or 0) > 0 and downed.get(target["id"], -math.inf) < now - LOOK_FRESH

    def fresh_look(self, now: float) -> dict[str, Any] | None:
        """The last pick's snapshot while it is fresh (LOOK_FRESH: pick runs at every press of a
        fight), else None - between fights an old one would put a trap down at nothing."""
        look: dict[str, Any] | None = self.__dict__.get("last_look")      # (a test's book made without __init__)
        if look is None or now - float(self.__dict__.get("last_look_at", 0.0)) > LOOK_FRESH:
            return None
        return look

    def strikers_within(self, radius: float) -> list[dict[str, Any]]:
        """The monsters striking at us or our pet (attackers) that stood within radius of us in the
        last pick's fresh look (fresh_look); none without one."""
        look = self.fresh_look(clock_for(self.b).time())
        if not look or radius <= 0:
            return []
        me = look["self"]
        hitting = self.b.attackers()
        return [e for e in look.get("entities", ()) if e.get("id") in hitting and e.get("hp", 0) > 0
                and math.hypot(e["x"] - me["x"], e["y"] - me["y"]) <= radius]

    def healer(self) -> Skill | None:
        """The class's own quick heal on our keys, or None: a single-target heal with no
        channelling and no cooldown (Sorceress Healing Wave, Priest Heal), the cheapest in mana.
        Farming alone with a monster selected it lands on us (the game's own casts show it), and
        at one cast per global cooldown it heals several times faster than a red potion."""
        if not hasattr(self, "_healer"):
            cands = [dict(x, page=pg) for pg, row in self.slots.items() for x in row
                     if self.quick_heal(x) and self.allowed(x, urgent=True)]
            self._healer = min(cands, key=lambda x: (x.get("mana_pct") or 99, x["page"]), default=None)
        return self._healer

    def ready_in(self, now: float, *, burst: bool = False) -> float:
        """Seconds until a press can be cast. Every character has its own global cooldown - the
        shortest gap between two of its casts, measured from the game's cast reports (a Warrior
        ~1.0 s, a Hunter ~1.2 s, a Sorceress ~1.5 s; buffs that speed attacks shorten it) - and it
        runs from the game's last cast, not from our key press. A press the game didn't take is
        tried again soon. Only a press repeated until the game casts it (burst) goes early: one sent
        once, before the cooldown ends, is simply refused."""
        if not self.confirm:
            return 0.0
        pending_wait = 0.0
        if self.class_play.combo_channels and self.available_to_channel_without_penalty:
            gcd = self.gcd() * (self.combos.gcd_factor(now) if self.combos else 1.0)
            pending_wait = max((t + gcd - now for name, t in self.pending.items()
                                if name not in self.class_play.releases and not (self.skill(name) or {}).get("no_gcd")),
                               default=0.0)
        if self.ice is not None:
            pending_wait = max(pending_wait, self.ice.channel_left(now))    # (an arrow still being channelled)
        if self.press_confirmed:
            repeated = (burst or self.burst_pick) and self.b.p.get("press_burst", True)
            early = BURST_EARLY if repeated else 0.0
            gcd = self.gcd() * (self.combos.gcd_factor(now) if self.combos else 1.0)
            return max(0.0, pending_wait, self.last_cast + gcd - self.lead() - early - now)
        return max(0.0, pending_wait, self.last_press + RETRY - now)

    def lead(self) -> float:
        """How early to press: most of the measured trip from press to cast report (the report
        arrives that late after the cast, and the press needs that long to arrive), so the press
        reaches the server as the cooldown ends - a little after, never before."""
        trips: list[float] = getattr(self, "trips", [])
        t = sorted(trips)
        if len(t) < 3:
            return LEAD
        return min(0.4, max(0.05, 0.8 * t[len(t) // 2]))

    def gcd_wait(self, now: float) -> bool:
        """True while the game's global cooldown from our last cast still runs."""
        return self.ready_in(now) > 0

    def unheard(self, name: str) -> bool:
        """A skill of ours the game may cast without a word (classplay unheard), with no sound of it to
        hear either and no cast report of it ever seen: taken as cast when pressed."""
        return (name in self.class_play.unheard and self.confirm and not self.silent(name)
                and name not in self.__dict__.get("reported", ()))

    def _us(self) -> dict[str, Any]:
        """Our own record now (the bot's `mem self`), {} with a bot that has none (a test's)."""
        look: Callable[[], dict[str, Any]] | None = getattr(self.b, "me", None)
        return look() if callable(look) else {}

    def our_hp(self) -> float | None:
        """Our HP now, None when it can't be read."""
        hp = self._us().get("hp")
        return None if hp is None else float(hp)

    def _repeating(self) -> bool:
        """The press being picked is repeated until the game casts it (ready_in)."""
        return self.burst_pick and bool(self.b.p.get("press_burst", True))

    def early_wait(self, x: Skill, now: float) -> float:
        """Seconds before a press of x sent once can go: for a skill taken as cast (unheard), inside the
        global cooldown the game would refuse it and nothing would say so."""
        if x.get("no_gcd") or not self.unheard(x["name"]):
            return 0.0
        wait = self._global_cooldown_over(now) - self.lead() - now
        return wait if wait > 1e-6 else 0.0

    def too_early(self, x: Skill, now: float) -> bool:
        """x can't go as a single press yet (early_wait); a press that is repeated can."""
        return not self._repeating() and self.early_wait(x, now) > 0

    def in_doubt(self, name: str, now: float) -> bool:
        """A skill taken as cast and never reported, last pressed at least TRUST_RETRY ago: the game may
        have refused it without a word (a silence, say), so it may be pressed again when it matters."""
        blind: dict[str, tuple[float, float | None]] = getattr(self, "blind", {})  # (a test's book: none)
        sent = blind.get(name)
        return sent is not None and self.unheard(name) and now - sent[0] >= TRUST_RETRY

    def _hurt_since(self, name: str, me: dict[str, Any]) -> bool:
        """Our HP is under what it was at that press: a shield raised then isn't taking the blows."""
        blind: dict[str, tuple[float, float | None]] = getattr(self, "blind", {})
        sent = blind.get(name)
        return sent is not None and sent[1] is not None and hp_pct(me) < sent[1]

    def _may_trust(self, x: Skill, now: float, us: dict[str, Any], repeated: bool) -> bool:
        """Is a press of x that nothing will report likely to go off? Not while our walking speed is 0 (a
        monster's stun may hold us) or our MP, as last read, can't pay for it, nor a press sent once
        inside the global cooldown. One not trusted waits for its report, and is tried again."""
        magic: tuple[float, float] | None = getattr(self.b, "heal_magic", None)
        if us.get("speed") == 0 or (isinstance(magic, tuple) and magic_short(x, *magic)):
            return False
        return repeated or self.early_wait(x, now) <= 0

    def press_until(self, name: str) -> float | None:
        """For a press of name taken as cast: until when presses of it go on (the end of the global
        cooldown, should it have gone a moment early). None for any other press."""
        return self.trusted[1] if self.trusted is not None and self.trusted[0] == name else None

    def _take_on_trust(self, choice: Skill, now: float) -> None:
        """No report or sound will say this press cast: its cooldown runs from now, so it isn't
        pressed again and again. Inside the global cooldown its presses go on until that cooldown is
        over, with a margin (the game refuses the early ones), and the next attack is timed as after a
        cast that went off then."""
        name = choice["name"]
        self.used[name] = self.used[self.cd_group(choice)] = now
        if self.ice is not None:
            self.ice.on_trust(name, now)
        applog.field({"kind": "unheard_press", "who": getattr(self.b, "character", None), "ms": int(now * 1000),
                      "skill": name})
        if choice.get("no_gcd"):
            self.trusted = (name, now)
            return
        free = self._global_cooldown_over(now)
        self.trusted = (name, now if free <= now else free + TRUST_MARGIN)
        self.last_press, self.last_press_skill, self.burst_sent_at = now, name, None
        self.last_cast = max(now, free) + self.lead()      # (about when its report would have come)
        self.press_confirmed = True

    def _global_cooldown_over(self, now: float) -> float:
        """When the game takes a press again: a global cooldown after our last cast, or after a press
        still unreported. While too few casts have measured it, the longest one seen (TRUST_GCD)."""
        base = self.last_cast if self.press_confirmed else max(self.last_cast, self.last_press)
        if not base:
            return now
        samples = self.gaps if self.paced_gaps is None else self.paced_gaps
        measured = sum(1 for x in samples if 0.3 < x < 5) >= 4
        return base + (self.gcd() if measured else max(self.gcd(), TRUST_GCD))

    def pressed(self, choice: Skill, now: float, *, repeated: bool = False) -> None:
        """Record a press of choice. repeated: its caller presses it again until the game casts it, as
        the fight does with what it picks for a burst."""
        name = choice["name"]
        if self.unheard(name):
            us = self._us()
            self.__dict__.setdefault("blind", {})[name] = (now, hp_pct(us) if us.get("maxhp") else None)
            if self._may_trust(choice, now, us, repeated or self._repeating()):
                self._take_on_trust(choice, now)
                return
            # not taken on trust: its refusal window alone holds it back, not a buff's long wait (BUFF_RETRY)
            self.__dict__.get("buff_tried", {}).pop(name, None)
        if self.trusted is not None and self.trusted[0] == name:
            self.trusted = None           # (this press waits for its report, as any other)
        if choice["name"] in self.class_play.combo_channels:
            self.available_to_channel_without_penalty = False
            if self.combos:
                for channel in self.class_play.combo_channels:
                    self.combos.primed.pop(channel, None)
        if choice["name"] not in self.class_play.releases and not choice.get("no_gcd"):
            # (a press outside the global cooldown leaves the attack's press timing alone)
            self.last_press = now
            self.last_press_skill = choice["name"]
            self.burst_sent_at = None
            self.press_confirmed = False
            if self.confirm and self.paced_gaps is None:
                self.paced_gaps = []  # passive observations must not gate an active rotation
        if self.confirm:
            self.pending[choice["name"]] = now      # counted as used when the game says it cast
            # a silent skill is a buff on us: aimed at no monster, so the monster's death (forget_target)
            # or a map change (forget_the_map) doesn't drop its press before its sound is heard
            self.pending_target[choice["name"]] = None if self.silent(choice["name"]) else self.target_id
            if self.ice is not None:
                self.ice.on_press(choice["name"])
        else:
            self.used[choice["name"]] = now
            self.used[self.cd_group(choice)] = now

    def own_heal_mark(self) -> float | None:
        """The HP percent under which heal_now heals us with the quick heal (heal_below, a rest's
        rest_until + 1), or None when no skill heals us (no quick heal on our keys, heal_with_skill off,
        or a class rule that keeps it back)."""
        h = self.healer()
        if not h or not self.b.p.get("heal_with_skill", True) or not self.b.p.get("smart_skills", True):
            return None
        if not self.allowed(h, True):
            return None
        mark = float(self.b.p.get("heal_below", 85))
        if getattr(self.b, "resting", False):
            mark = max(mark, rest_goal(self.b.p) + 1)
        up_to: float | None = getattr(self.b, "heal_up_to", None)
        return max(mark, up_to) if up_to else mark

    def heal_now(self, me: dict[str, Any], now: float) -> Press | str | None:
        """(key, name) of our quick heal when HP is under the profile's heal_below, "wait" while
        the global cooldown runs, else None."""
        h = self.healer()
        if not h or not self.b.p.get("heal_with_skill", True):
            return None
        mark = self.b.p.get("heal_below", 85)
        if getattr(self.b, "resting", False):
            mark = max(mark, rest_goal(self.b.p) + 1)              # a rest waits for this much HP
        up_to: float | None = getattr(self.b, "heal_up_to", None)
        if up_to:
            mark = max(mark, up_to)                                # healing up out of town after a flee
        if hp_pct(me) >= mark or not self.allowed(h, self.low_hp(me)):
            return None
        if self.gcd_wait(now):
            return "wait"
        if not self.ready(h, now):
            return None
        return self.press_support(h, now)

    def _pyroblast_wasted_on(self, target: dict[str, Any], v: _PickView) -> bool:
        return elf_combos.pyroblast_wasted_on(self, target, v)

    def _switch_target(self, new_tid: int | None) -> None:
        """Handle target transition, preserving combo state across targets."""
        self.target_id = new_tid

    def _adjust_pyroblast_target(self, choice: Skill | None, target: dict[str, Any], v: _PickView) -> Skill | None:
        if not self.class_play.combo_channels:
            return choice         # (a class whose combos free no channel has nothing to save)
        return elf_combos.adjust_pyroblast_target(self, choice, v, lambda: self._pyroblast_wasted_on(target, v))

    def pick(self, snap: dict[str, Any], target: dict[str, Any], *,
             target_check: Callable[[Skill], bool] | None = None, burst: bool = False) -> Press | str | None:
        """(key, skill name) to press now, or None to fall back to the profile's attack keys. burst: the
        caller presses it again until the game casts it, so it may go just before the global cooldown
        ends (ready_in)."""
        self.burst_pick = burst
        self.ring_press = None
        if self.ice is not None:
            # every pick looks at our HP: a shield used up must be seen
            self.ice.shielded(clock_for(self.b).time())
        try:
            return self._choose(snap, target, target_check)
        finally:
            self.burst_pick = False

    def _choose(self, snap: dict[str, Any], target: dict[str, Any],
                target_check: Callable[[Skill], bool] | None) -> Press | str | None:
        if not self.ok:
            return None
        now = clock_for(self.b).time()
        me = snap["self"]
        # (strikers_within, emergency's control skills: only while this look is fresh, never between fights)
        self.last_look, self.last_target, self.last_look_at = snap, target, now
        self._switch_target(target.get("id"))
        self.read_casts(me["id"])
        if self.gcd_wait(now):
            # A panic button outside the global cooldown (Concentrated Will, Summon Spirit) still
            # goes now: emergency() lets only those through while the cooldown runs. So do the
            # free presses (free_press): the wait after every cast is their moment.
            return (self.emergency(me, now, fighting=True) or self.class_press(me, now, (False, 0), free=True)
                    or self.free_press(me, now) or "wait")
        # 0. ourselves first: a heal while HP is down, a dispel when a debuff is on us, buffs
        from . import bosses
        tgt_big = ((target.get("maxhp") or target.get("hp") or 0) >= LONG_FIGHT_HP * max(1, me["maxhp"])
                   or bosses.is_boss(target))      # a boss is a long fight, whatever its HP
        near_target = sum(1 for e in snap["entities"] if is_foe(e)
                          and math.hypot(e["x"] - target["x"], e["y"] - target["y"]) <= PACK_RADIUS)
        up = self.page()
        skills, wanted = self._usable(up, self.low_hp(me), now)
        skills, wanted = self._away_from_zones(me, target, skills, wanted)
        self._last_big = tgt_big
        waiting = self._waiting(now)
        skills = [s for s in skills if not self.held_back(s, tgt_big) and s["name"] not in waiting]
        ignition = next((s for s in skills if s["name"] in self.class_play.releases), None)
        if ignition is not None:
            skills.remove(ignition)
        if not skills and not wanted:
            return self.support(me, now, fight=(tgt_big, near_target))
        v = _PickView(self, snap, target, skills, up, now)
        v.big = tgt_big
        self._keep_for_packs(v)
        self._last_pack_size = self._channel_pack(v)
        channel = self._freed_channel(v, skills, wanted)
        if channel:
            return self._press_pick(channel, skills, up, now, v.in_range, ignition=ignition,
                                    target_check=target_check)
        mine = self.support(me, now, fight=(tgt_big, near_target))
        if mine:
            return mine
        # 1. in trouble: a shield support() didn't already use; 2. the Mage's room for a channel, or a
        # ranged class with a monster on top of it: jump away
        choice = (self._trouble_choice(v) or (self.ice.room(v) if self.ice is not None else None)
                  or self._kite_choice(v))
        # Fire Impact follow-ups and unlocked channels go before the player's ready attacks.
        if not choice and self.combos and (self.pending_channelling or self.available_to_channel_without_penalty):
            elements = self.points(now) if self.class_play.resource == "elements" else None
            choice = self.combos.pick(skills, target, now, v.in_range, elements)
        # the player's own: skills set to "whenever ready" go before the bot's choices
        if not choice and wanted:
            done, answer = self._wanted_choice(v, wanted, target_check)
            if done:
                return answer
        # combos: what our last casts set up (a frozen target for Ice Lance, a cooldown a critical hit
        # ended), what a talent wants kept on the target, fire elements to release
        if not choice and self.combos:
            elements = self.points(now) if self.class_play.resource == "elements" else None
            choice = self.combos.pick(skills, target, now, v.in_range, elements)
        marks = self.sure_marks(now) if self.class_play.mark_shots else None
        if not choice:
            choice = self._attack_choice(v, marks)
        if self.combos:
            worth = functools.partial(self.ice.filler_worth, now=now) if self.ice is not None else None
            choice = self.combos.filler(self.combos.before(choice, skills, v.in_range), skills, v.in_range,
                                        worth)
        choice = self._adjust_pyroblast_target(choice, target, v)
        if not choice:
            return None
        press = self._press_pick(choice, skills, up, now, v.in_range, ignition=ignition, target_check=target_check)
        self._note_counted(choice, v, press, now)
        return press

    def _concentrated(self, now: float) -> bool:
        """A talent's stronger damage runs (combos: concentrate)."""
        check: Callable[[float], bool] | None = getattr(getattr(self, "combos", None), "concentrated", None)
        return check is not None and check(now)       # (a test's book may hold a stand-in)

    def _waiting(self, now: float) -> set[str]:
        """The skills a talent holds until another is cast (combos: then, wait)."""
        check: Callable[[float], set[str]] | None = getattr(getattr(self, "combos", None), "waiting", None)
        return check(now) if check is not None else set()

    def _biggest_choice(self, v: _PickView) -> Skill | None:
        """The biggest direct attack ready, by its text's damage, an area one counted for each monster it
        would hit: for the seconds of stronger damage (Spiritual Concentration). Not a damage over time:
        its damage comes over far longer than those seconds."""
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

    def better_standing(self, snap: dict[str, Any], target: dict[str, Any]) -> bool:
        """A channelled attack, which a step breaks, is what this target should get now: one the player
        wants whenever it is ready, or one that does more for its time than every instant attack. A fight
        carried on while walking stops for it. Presses nothing."""
        now = clock_for(self.b).time()
        up = self.page()
        skills, wanted = self._usable(up, False, now)
        if not any(s.get("cast") and not self.unpenalized(s) for s in skills + wanted):
            return False
        v = _PickView(self, snap, target, [s for s in skills if s["name"] not in self.class_play.releases], up, now)
        if any(s.get("cast") and not self.unpenalized(s) and v.in_range(s) for s in wanted):
            return True
        v.skills = [s for s in v.skills if not self.held_back(s, v.big)]
        self._keep_for_packs(v)
        marks = self.sure_marks(now) if self.class_play.mark_shots else None
        best = self._long_fight_choice(v) or self._damage_choice(v, getattr(self.b, "pack_min", 3), marks or 0)
        return best is not None and bool(best.get("cast")) and not self.unpenalized(best)

    def _away_from_zones(self, me: dict[str, Any], target: dict[str, Any], skills: list[Skill],
                         wanted: list[Skill]) -> tuple[list[Skill], list[Skill]]:
        """Without the jumps that would take us into a danger zone: a charge or leap at a target next
        to one, the Escape straight back into one."""
        from . import hazards
        from .botparts.parts import as_bot
        if hazards.lands_by_zone(as_bot(self.b), target):
            skills = [s for s in skills if s.get("role") != "engage"]
            wanted = [s for s in wanted if s.get("role") != "engage"]
        if any(map(self.jump_back_skill, (*skills, *wanted))) and hazards.jumps_into_zone(as_bot(self.b), me,
                                                                                       target, JUMP_BACK):
            skills = [s for s in skills if not self.jump_back_skill(s)]
            wanted = [s for s in wanted if not self.jump_back_skill(s)]
        return skills, wanted

    def held_back(self, s: Skill, big: bool) -> bool:
        """An attack its class profile keeps for a long fight (long_fight_only), and this isn't one.
        An activated talent that wants it on every target (Divine Whip: Mind Whip) wins."""
        rule: classplay.Use | None = s.get("rule")
        if rule is None or rule.kind != "long_fight_only" or big:
            return False
        return s["name"] not in classplay.kept(self.class_play, self.talents)

    def _usable(self, up: int, urgent: bool, now: float) -> tuple[list[Skill], list[Skill]]:
        """(skills the bot may pick now, the player's "whenever ready" ones), from both pages; a
        skill on both counts as on the page that is up (no flip needed for it)."""
        skills: list[Skill] = []
        seen: set[str] = set()
        wanted: list[Skill] = []
        for pg in self.pages(up):
            for s in self.slots.get(pg, []):
                if (s["name"] in seen or not self.allowed(s, urgent) or not self.ready(s, now)
                        or not self.affordable(s, now)):
                    continue
                if (
                    s.get("cast")
                    and not self.unpenalized(s)
                    and getattr(self, "on_the_move", False)
                ):
                    continue          # a channel (Pyroblast, Blazing Storm) breaks the moment we walk on
                if self._channeling_restricted(s) or self._swing_breaks(s, now):
                    continue
                seen.add(s["name"])
                if s["name"] not in self.class_play.releases and s.get("use") == "ready" and s.get("role") not in NEVER_READY:
                    wanted.append(dict(s, page=pg))
                if s.get("role") not in NEVER:
                    skills.append(dict(s, page=pg))
        return skills, wanted

    def _trouble_choice(self, v: _PickView) -> Skill | None:
        choice = None
        if v.hp_share < self.b.p.get("defend_below", 40):
            # (a magic-only shield: in emergency(), after the others and the big heals)
            choice = v.first("defensive", lambda s: not self.magic_only(s) and (
                self.shield(s) == "free" or (self.shield(s) == "attack" and v.hp_share < 30)))
        if not choice and v.near_me and v.hp_share < 60 and self.class_play.style == "ranged":
            choice = v.first("mobility", lambda s: "jump backward" in s.get("text", "").lower())
        return choice

    def _kite_choice(self, v: _PickView) -> Skill | None:
        """A jump backward away from a monster on top of us that has struck lately (KITE_BELOW):
        it walks back to us while we keep shooting. None unless the jump is sure to go away from
        it, along walkable ground, and land within reach of the target."""
        if v.hp_share >= KITE_BELOW:
            return None
        jumps = [s for s in v.skills if self.jump_back_skill(s)]
        if not jumps or self.b.reach() < 8:
            return None
        att = set(self.swinging(v.now))
        on_top = [e for e in v.foes if e["id"] in att
                  and math.hypot(e["x"] - v.me["x"], e["y"] - v.me["y"]) <= KITE_ON_TOP]
        if not on_top:
            return None
        from .. import atlas
        land = jump_landing(atlas.model(self.b.map_id()), v.me, v.target)
        if land is None:
            return None           # the target on our very spot, or a wall on the way
        ux, uy = (land[0] - v.me["x"]) / JUMP_BACK, (land[1] - v.me["y"]) / JUMP_BACK
        if any((e["x"] - v.me["x"]) * ux + (e["y"] - v.me["y"]) * uy > 0.5 for e in on_top):
            return None           # one stands where the jump would go: it would land beside it
        if math.hypot(v.target["x"] - land[0], v.target["y"] - land[1]) > self.b.reach():
            return None
        return jumps[0]

    def _wanted_choice(self, v: _PickView, wanted: list[Skill],
                       target_check: Callable[[Skill], bool] | None = None) -> tuple[bool, Press | None]:
        """The hardest hitter of the player's "whenever ready" skills (a buff or heal among them on
        the stationary key, at us). (True, the answer) when pick is done, (False, None) to go on."""
        mine = [s for s in wanted if s.get("role") in SELF_ROLES or v.in_range(s)]
        if not mine:
            return False, None
        pick = max(mine, key=lambda s: (v.score(s), s["page"] == v.up))
        if pick.get("role") not in SELF_ROLES:
            return True, self._press_pick(pick, v.skills, v.up, v.now, v.in_range, target_check=target_check)
        if pick["page"] == v.up or self.bring(pick["page"]):
            self.pressed(pick, v.now)
            return True, (pick.get("still") or pick["key"], pick["name"])
        return False, None

    def _attack_choice(self, v: _PickView, marks: int | None) -> Skill | None:
        """What to attack with when nothing above chose: a long fight's debuffs, a pack's area
        skill (a Hunter's marked shots), else the strongest single-target skill or the base attack.
        (Control skills are left out on purpose for farming: a stun costs a global cooldown that
        damage would have used, and bosses ignore it.) An Assassin's own order goes first
        (assassin.Play: Kidney Strike is a critical window there, not a stun). While a talent makes the
        damage stronger, the biggest direct attack (_biggest_choice)."""
        choice = self.play.pick(v, v.now) if self.play is not None else None
        if not choice and self._concentrated(v.now):
            choice = self._biggest_choice(v)
        if choice:
            return choice
        # 3. a long fight: debuffs once per cooldown (Viper Sting, Sear, Armor Break ...)
        choice = self._long_fight_choice(v)
        # 4. A target past our base attack's reach that a shot at the marked targets still reaches:
        # the shot instead of a walk. (Nearer, _damage_choice weighs it by its marks.)
        need = getattr(self.b, "pack_min", 3)
        shots = self.class_play.mark_shots
        if not choice and marks and v.dist > self.base_range():
            choice = v.first("aoe", lambda s: s["name"] in shots)
        if not choice:
            choice = self._damage_choice(v, need, marks or 0)
        if self.ice is not None and self.combos:
            choice = self.ice.opener(choice, v)     # (an untouched monster far off: Ice Arrow first)
        return choice

    def _long_fight_choice(self, v: _PickView) -> Skill | None:
        """A long fight's debuff worth its cast, else a damage over time that isn't running on the target."""
        if not v.big:
            return None
        worth = [x for x in v.skills if x.get("role") == "debuff" and v.in_range(x) and self.debuff_worth(x, v.hp_share)]
        return (max(worth, key=lambda x: (self.debuff_worth(x, v.hp_share), x["page"] == v.up), default=None)
                or v.first("dot", lambda s: not v.running(s)))

    def _damage_choice(self, v: _PickView, need: int, marks: int = 0) -> Skill | None:
        """5. The attack that does the most damage now: an area skill's damage counts once for
        every monster it would hit, so it goes whenever that beats the best single hit - on two
        monsters, or on one when it hits harder than anything else. A fixed number of monsters
        (3 in the field, 2 in a cave) kept casters on their single hits in the field, where
        monsters stand apart: a Witcher, with no single-target skill, only ever fired Shadow
        Arrow. Area skills are weighed against each other the same way, not by how many targets
        they could take: an Elf in a pack cast only the 3-second Blazing Storm channel, never
        Fire Surge, which does twice the damage for the time. An area skill whose text gives no
        damage (Blizzard, Icicle) still goes on a pack of `need` monsters, as before.
        A shot at the marked targets (the class's mark_shots) counts once for every sure mark
        (sure_marks); an area skill its class keeps for packs (pack_only) goes only when it would
        hit PACK_HITS monsters, or on a long fight. v.counted keeps how many each area skill was
        counted to hit, for the field log."""
        skills = v.skills
        shots = self.class_play.mark_shots
        # the Orc's Bloodthirsty (rage, heals 30% of its damage) is its hardest single hit
        single = v.first(("single_target", "lifesteal")) or v.first("finisher")
        base = v.first("base_attack")
        if single and base and v.score(single) < v.score(base):
            single = None             # a long channel that hits no harder than the base attack
        single = single or base
        best, best_value = single, v.score(single) if single else 0.0
        unknown: tuple[int, Skill] | None = None
        for s in skills:
            if s.get("role") != "aoe" or not v.in_range(s):
                continue
            hits = marks if s["name"] in shots else v.area_hits(s)
            if not hits:
                continue          # (no sure mark: a shot at the marked targets would hit nothing)
            if self.pack_kept(s) and hits < classplay.PACK_HITS and not v.big:
                continue          # one monster: a single-target attack does as much for far less mana
            v.counted[s["name"]] = hits
            if not s.get("attack"):
                if hits >= need and (unknown is None or hits > unknown[0]):
                    unknown = (hits, s)
                continue
            value = v.score(s) * hits
            if value > best_value or (best is not None and value == best_value and best.get("role") == "aoe"
                                      and (s.get("bonus_pct") or 0, s["page"] == v.up)
                                      > (best.get("bonus_pct") or 0, best["page"] == v.up)):
                best, best_value = s, value
        if unknown is not None and (best is None or best.get("role") != "aoe"):
            return unknown[1]
        return best

    def fallback(self, now: float, reaches: Callable[[Skill], bool] | None = None, *,
                 target_check: Callable[[Skill], bool] | None = None) -> Press | None:
        """A press when pick() found nothing: the hardest-hitting attack the player allows whose own
        cooldown is over, even one refuse() set aside for a while. Pressing the profile's attack
        keys instead would cast whatever sits on them, a skill set to Never included; pressing
        nothing let a simulated Hunter whose two skills were both set aside stand and die. None
        when there is no such skill (only Never ones, or all cooling down).

        reaches: which of them this target is in range of now (fighting: reaches(s, distance)).
        Without it every skill counts, as before; with it a press is never made at a monster out
        of the skill's own range, where the server would refuse the cast."""
        up = self.page()
        weight: Callable[[Skill], float] = self.combos.weight if self.combos else (lambda s: 1.0)
        gcd = self.gcd()
        in_range: Callable[[Skill], bool] = reaches or (lambda s: True)
        cands = [dict(s, page=pg) for pg, row in self.slots.items() for s in row
                 if self.allowed(s) and s.get("role") not in NEVER and s.get("role") not in CALM_ROLES
                 and s["name"] not in self.class_play.releases
                 and not self.class_pressed(s)          # (the class profile presses those itself: a trap)
                 and (s["name"] not in self.class_play.mark_shots or self.affordable(s, now))
                 and in_range(s)
                 and not self._channeling_restricted(s)
                 and not self._swing_breaks(s, now)
                 and now - self.used.get(self.cd_group(s), 0) >= self.full_cd(s) + 0.3]
        if not cands:
            return None
        waiting = self._waiting(now)
        best = max(cands, key=lambda s: (
            # off a long fight: only when nothing else is left, as is an area attack kept for packs, or
            # a skill a talent holds until another is cast
            not (self.held_back(s, self._last_big) or (self.pack_kept(s) and not self._last_big)
                 or s["name"] in waiting),
            s["page"] == up,
            damage_rate(s, weight(s), gcd, unpenalized=self.unpenalized(s)),
        ))
        self.__dict__.setdefault("predicted", {}).pop(best["name"], None)   # (no count of monsters behind this press)
        return self._press_pick(best, cands, up, now, in_range, target_check=target_check)

    def _note_counted(self, choice: Skill, v: _PickView, press: Press | None, now: float) -> None:
        """An area skill picked by how many monsters it would hit, and pressed as picked (not swapped
        for another one on a page that wouldn't turn): keep that count, with when, for its cast's field
        record ("predicted", beside the hits it made). Any other press of it drops an older count."""
        held: dict[str, tuple[int, float]] = self.__dict__.setdefault("predicted", {})
        n = v.counted.get(choice["name"])
        if press is not None and press[1] == choice["name"] and n is not None:
            held[choice["name"]] = (n, now)
        elif press is not None:
            held.pop(press[1], None)

    def _keep_for_packs(self, v: _PickView) -> None:
        """Take out of this pick, whatever would choose them, the area attacks the class keeps for
        packs (pack_only) that would hit fewer than PACK_HITS monsters, off a long fight. A combo
        that readies one (the Hunter's Call of the Wilderness: a critical Arcane Shot readies Rapid
        Arrows) went on choosing it on a single monster (a simulated hour: 12 Rapid Arrows on one)."""
        v.skills[:] = [s for s in v.skills
                       if not (self.pack_kept(s) and not v.big and v.area_hits(s) < classplay.PACK_HITS)]

    @staticmethod
    def pack_kept(s: Skill) -> bool:
        """An area attack its class profile keeps for packs (classplay pack_only)."""
        rule: classplay.Use | None = s.get("rule")
        return rule is not None and rule.kind == "pack_only"

    def _press_pick(self, choice: Skill, skills: list[Skill], up: int, now: float,
                    in_range: Callable[[Skill], bool], *, ignition: Skill | None = None,
                    target_check: Callable[[Skill], bool] | None = None) -> Press | None:
        """Get the chosen skill's page (bring; else the best of its kind on this page) and record the
        press: (key, name), or None."""
        if choice["page"] != up and not self.bring(choice["page"]):
            # can't reach it: the best of the same kind on this page, else nothing special
            same = [s for s in skills if s["page"] == up and s.get("role") == choice.get("role") and in_range(s)]
            if not same:
                return None
            # the hardest hitter of that kind there, not simply the first one on the page
            weight: Callable[[Skill], float] = self.combos.weight if self.combos else (lambda s: 1.0)
            gcd = self.gcd()
            choice = max(same, key=lambda s: damage_rate(
                s, weight(s), gcd, unpenalized=self.unpenalized(s),
            ))
        chain = self.chain
        if (choice["name"] in self.class_play.combo_channels and chain is not None
                and choice["name"] != chain.channel_name()):
            return None
        if target_check is not None and choice.get("role") not in CALM_ROLES and not target_check(choice):
            return None
        # Resolve the attack's page first: a failed flip may have changed the planned skill.
        if (ignition is not None and self.combos and chain is not None and in_range(ignition)
                and (not self.b.p.get("points_key") or self.points(now) is not None)
                and chain.ignition_before(choice, self.points(now) if self.class_play.resource == "elements" else None)
                and (ignition["page"] == choice["page"] or self.bring(ignition["page"]))):
            if ignition["page"] != choice["page"] and target_check is not None and not target_check(choice):
                return None
            for channel in self.class_play.combo_channels:
                self.combos.primed.pop(channel, None)
            self.combos.primed[choice["name"]] = float("inf")
            choice = ignition
        if self._channeling_restricted(choice):
            return None
        self.pressed(choice, clock_for(self.b).time())
        return choice["key"], choice["name"]
