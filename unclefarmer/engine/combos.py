"""Combos: one skill setting up the next, as the game's own texts describe them.

Most of them come from talents. Each class has two talent paths that exclude each other, and a
talent only works while it is activated (IN op=14 / `mem skills` talents: "id,1,name"; the client
plays its "worn" sound for those). So a combo is used only when its talent is activated AND every
skill it names is on one of our keys. A few come from the skill texts themselves and need no
talent (Frost Nova freezes for Ice Lance, Pyroblast's fire elements for Ignition...).

What a rule can say, with the texts that ask for it:
  keep      press it whenever it is ready (and, with lasts, not already on the target):
            Corrosion Spell for Enhanced Explosion, Aqua Jet for Ice Finger, Mind Whip for Divine
            Whip, Leap Slash for Powerful Leap Attack.
  while_on  press it while another of our skills is on the target: Skeleton Explosion on a
            corroded target always crits.
  then      after one skill, the next is this one (within a few seconds): Sweep Attack after
            Cleave, Ice Lance on a target Frost Nova froze or Ice Arrow condensed. With wait, the
            second is pressed only then (Cleave Combo: Sweep Attack waits for Cleave).
  after_crit a critical hit of one skill makes the target take more of another, for a while
            (Severe Wound: Rupture's bleed on a target Cleave hit critically): pressed into it. With
            worth, only while the target's HP left is that many times what the critical hit took
            from it: a bleed on a target about to die is wasted.
  concentrate a critical hit makes the damage stronger for a few seconds (Spiritual
            Concentration): the biggest direct attack goes then (combat.SkillBook).
  reset     a critical hit of one skill ends another's cooldown (Call of the Wilderness, Flame
            Combo, Crisp Wisdom, Wisdom, Dead Toxin Surge, Divine Nova itself): pressed next.
  before    this one goes first when the other is about to be pressed: Aimed Shot's 22% for the
            attack after it is spent on Rapid Arrows or Marked Shot, not on Arcane Shot.
  release   spend what builders built: Ignition once Pyroblast and Blazing Storm made 5 fire
            elements (the rule's "at"; "cap": the most that can be built).
  filler    in place of the base attack: Ice Arrow, whose Ice Spikes add 20% each to Ice Lance.
  gcd       after this skill the global cooldown is shorter (Leap Slash halves it).
  fast      after a critical hit of this skill, attacks are faster for a while (Enrage).
  cd_less   a shorter cooldown (Freezing Cold: Ice Storm 1.5 s).
  spend_cd  each combo point spent takes a second off this skill's cooldown (Shadow of Erosion).
  streak    after this many critical hits in a row, one of these is cast at once (Blazing Combo).

Critical hits come in the cast packet itself: IN op=41's fifth section lists, for each target
our cast touched, "target,result,amount", and result & 7 == 5 is the game's critical hit (2 a
dodge, 4 a defence break, 6 a heal; the client's combat announcer reads the same field). The
agent passes them on from v28; with an older one the rules that need a critical hit stay off.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Sequence
from typing import TYPE_CHECKING, Any, TypeGuard

from ..i18n import _
from . import classplay

if TYPE_CHECKING:
    from .combat import SkillBook
    from .elf_combos import ElfChain

Rule = dict[str, Any]       # one of RULES: its talent, its kind's value, and options (window, lasts...)
Skill = dict[str, Any]      # a skill record on our keys (combat.Skill)

CRIT = 5                 # hit result (& 7) the game gives a critical hit
CRIT_AGENT = 28          # the first agent that reports hit results with our casts
WINDOW = 4.0             # a "then" follow-up waits this long for its skill, no longer
RESET_WINDOW = 8.0       # a skill whose cooldown a critical hit just ended is pressed within this
ON_MARGIN = 1.5          # a skill kept on the target is cast again this long before it runs out
RELEASE_CAP = 99         # a release rule that gives no "cap" builds without one

# Talents name skills by the names the skill list uses, except here.
ALIASES: dict[str, str] = {"Divine Whip": "Mind Whip"}   # the Priest's only whip; the talent's own text calls it this

RULES: list[Rule] = [
    # Warrior
    {"talent": "Cleave Combo", "then": ("Cleave", "Sweep Attack"), "wait": True},   # +15% Sweep Attack
    # +40% bleeding for 15 s, and Rupture bleeds over 15 s: only into a target that won't die at once
    {"talent": "Severe Wound", "after_crit": ("Cleave", "Rupture"), "lasts": 15.0, "worth": 3.0},
    {"talent": "Powerful Leap Attack", "keep": "Leap Slash"},
    {"talent": "Powerful Leap Attack", "gcd": ("Leap Slash", 0.5)},          # and +33% damage for 1 s
    # Orc
    {"talent": "Enrage", "fast": ("Bloodthirsty", 2.0, 0.5)},                # +100% attack speed, 2 s
    # Mage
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
    # (the Elf's, the Priest's, the Witcher's, the Hunter's and the Assassin's are in their class profiles:
    # classplay.py)
]

# what a combo is called in the log and the scan
SAY: dict[str, str] = {
    "then": "{a} then {b}", "keep": "{a} on every target", "while_on": "{a} while {b} is on the target",
    "reset": "{b} when {a} crits", "before": "{a} before {b}", "release": "{a} after {b}",
    "filler": "{a} instead of the base attack", "gcd": "{a}: shorter global cooldown after it",
    "fast": "faster attacks after {a} crits", "cd_less": "{a}: shorter cooldown",
    "spend_cd": "{a}: shorter cooldown as combos are spent", "streak": "{b} at once after critical hits",
    "after_crit": "{b} into a target {a} crit", "concentrate": "the biggest attack after a critical hit",
}
KINDS = ("then", "keep", "while_on", "reset", "before", "release", "filler", "gcd", "fast", "cd_less",
         "spend_cd", "streak", "after_crit", "concentrate")
NEEDS_CRIT = ("reset", "fast", "streak", "after_crit", "concentrate")


def _is_seq(v: object) -> TypeGuard[Sequence[object]]:
    """A tuple or a list of a rule's value (its parts)."""
    return isinstance(v, (tuple, list))


def _parts(v: object) -> Sequence[object]:
    """A rule's value as its parts: a tuple or list as it is, anything else alone."""
    return v if _is_seq(v) else (v,)


def _names(v: object) -> list[str]:
    """Every skill name a rule's value mentions ("*" = any of ours)."""
    out: list[str] = []
    for x in _parts(v):
        if isinstance(x, str):
            out.append(x)
        elif _is_seq(x):
            out += _names(x)
    return out


def active_talents(skills_mem: dict[str, Any] | None) -> set[str]:
    """Names of the activated talents in a `mem skills` answer."""
    rows: list[dict[str, Any]] = (skills_mem or {}).get("talents", [])
    return {r["name"] for r in rows if r.get("b") == 1 and r.get("name")}


def _on(part: object, on_keys: Collection[str]) -> bool:
    """A rule's part is there: a skill on a key, any of a list of alternatives, "*", a number."""
    if isinstance(part, str):
        return part == "*" or part in on_keys
    if _is_seq(part):
        return any(_on(x, on_keys) for x in part)
    return True


assert all(sum(k in r for k in KINDS) == 1 for r in [*RULES, *classplay.all_combos()]), "one kind per rule"


def rules_for(talents: Collection[str], on_keys: Collection[str], cls: str | None = None) -> list[Rule]:
    """The rules that apply: talent activated (or none needed) and the skills it names on keys
    (of a list of alternatives - Rapid Arrows, Burst Shot or Marked Shot - one is enough).
    cls: the character's class, whose profile adds its own rules; without one, every class's
    (a skill belongs to one class, so the others' never find their skills on our keys)."""
    out: list[Rule] = []
    own = list(classplay.of(cls).combos) if cls in classplay.PLAYS else classplay.all_combos()
    for r in [*RULES, *own]:
        if r["talent"] and r["talent"] not in talents:
            continue
        kind = next(k for k in KINDS if k in r)
        v = r[kind]
        parts: Sequence[object] = (v if _is_seq(v) and isinstance(v, tuple) else (v,))     # a list is one part here
        if all(_on(x, on_keys) for x in parts):
            out.append(dict(r, kind=kind))
    return out


def describe(rule: Rule) -> str:
    v = rule[rule["kind"]]
    names = [n for n in _parts(v) if not isinstance(n, (int, float))]
    a = names[0] if names else ""
    b = names[1] if len(names) > 1 else ""
    if rule["kind"] == "streak":
        a, b = "", v[1]
    def fmt(x: object) -> object:
        return " / ".join(_names(x)) if _is_seq(x) else ("any skill" if x == "*" else x)
    text = SAY[rule["kind"]].format(a=fmt(a), b=fmt(b))
    return "%s (%s)" % (text, rule["talent"]) if rule["talent"] else text


def damage_bonus(talents: Collection[str], on_keys: Collection[str]) -> dict[str, int]:
    """{skill: extra %} from activated talents that make one skill hit harder ("Increase 22% Ice
    Lance Damage", "increasing 12% Blade Strike damage"): a tie-break between similar skills."""
    from .combat import talent_texts
    out: dict[str, int] = {}
    for name, text in talent_texts().items():
        if name not in talents:
            continue
        for pct, skill in re.findall(r"increas\w* (\d+)% ([A-Z][\w' ]+?) damage", text, re.I):
            name = str(skill).strip()
            name = ALIASES.get(name, name)
            if name in on_keys:
                out[name] = out.get(name, 0) + int(pct)
    return out


class Combos:
    """The combos for one character, with what our last casts set up. Every class's rules run
    here; a class whose combos need more than rules (the Elf's fire chain) gets its module from
    its class profile (classplay), held as chain and called at fixed points."""

    reset_window = RESET_WINDOW

    def __init__(self, book: SkillBook, talents: Collection[str], on_keys: Collection[str], crits: bool) -> None:
        self.book = book
        self.crits = crits                      # the agent reports critical hits
        cls: str | None = getattr(book, "cls", None)
        self.set_talents(talents, on_keys)
        self.primed: dict[str, float] = {}        # skill -> until: pressed next if it is ready
        self.last: tuple[str, float] | None = None    # (name, time) of our newest cast
        self.fast_until = 0.0
        self.streak = 0          # critical hits in a row (streak)
        self.built = 0           # fire elements since the last release, when there is no T-key reading
        # target id -> (when a critical hit opened it, the HP that hit took, 0 unknown) (after_crit)
        self.wounds: dict[int, tuple[float, int]] = {}
        self.concentrated_until = 0.0         # the damage is stronger until then (concentrate)
        module = classplay.module_for(cls)
        self.chain: ElfChain | None = module(self) if module is not None else None

    def set_talents(self, talents: Collection[str], on_keys: Collection[str]) -> None:
        """The rules of the activated talents for the skills on keys: at the start, and again when the
        book is read anew after a pause (what the casts set up stays)."""
        cls: str | None = getattr(self.book, "cls", None)
        self.talents = set(talents)
        rules = rules_for(talents, on_keys, cls)
        self.rules = [r for r in rules if self.crits or r["kind"] not in NEEDS_CRIT]
        self.missing_crit = [r for r in rules if not self.crits and r["kind"] in NEEDS_CRIT]
        self.bonus = damage_bonus(talents, on_keys)

    def of(self, kind: str) -> list[Rule]:
        return [r for r in self.rules if r["kind"] == kind]

    def lines(self) -> list[str]:
        return [describe(r) for r in self.rules]

    # ---------------------------------------------------------------- what the game told us
    def cast(self, name: str, t: float, target: int | None, crit: bool, hits: int | None,
             info: Skill) -> tuple[str, float] | None:
        """One of our casts, confirmed by the game. target = the id it was aimed at (or None);
        crit = it landed a critical hit; hits = how many targets it touched (None: unknown)."""
        prev = self.last
        self.last = (name, t)
        for r in self.of("then"):
            a, b = r["then"]
            if a != name:
                continue
            if "if_on" in r and not self.is_on(r["if_on"][0], target, t, r["if_on"][1]):
                continue
            self.primed[b] = t + r.get("window", WINDOW)
        self.primed.pop(name, None)
        attack = info.get("role") not in ("heal", "party_buff", "self_buff", "dispel", "defensive", "mobility")
        skip_streak = self.chain.on_cast(name, t, attack, crit) if self.chain is not None else False
        if crit:
            self._critical(name, t, attack)
            self._opened(name, t, target, attack and info.get("role") != "dot")
        if attack and info.get("role") != "dot" and not skip_streak:
            self._streak(t, crit)
        for r in self.of("release"):
            skill, builders = r["release"]
            if name in builders:
                self.built = min(r.get("cap", RELEASE_CAP), self.built + (hits or 1))
            elif name == skill:
                self.built = 0
        spent = info.get("combo_cost") or 0
        if spent:
            for r in self.of("spend_cd"):
                # not the skill's own spend (Blade Fury Dance's): whether the game takes it off the cooldown
                # the cast just started is not measured (one cast in a night), and a cut too many makes it
                # look ready early, pressed and refused
                if r["spend_cd"] != name:
                    self.book.cut_cooldown(r["spend_cd"], spent)
        return prev

    def _critical(self, name: str, t: float, attack: bool) -> None:
        """A critical hit: the cooldowns it ends (or primes), and a stretch of shorter global
        cooldowns."""
        for r in self.of("reset"):
            a, b = r["reset"]
            if name in _names(a) or (a == "*" and attack):
                if not r.get("keep_cd"):
                    self.book.clear_cooldown(b)
                if r.get("prime", True):
                    self.primed[b] = t + (WINDOW if r.get("keep_cd") else RESET_WINDOW)
        for r in self.of("fast"):
            if r["fast"][0] == name:
                self.fast_until = t + r["fast"][1]

    def _opened(self, name: str, t: float, target: int | None, direct: bool) -> None:
        """A critical hit: the target it opened for another skill (after_crit), and with a direct attack
        the seconds of stronger damage (concentrate)."""
        for r in self.of("after_crit"):
            if r["after_crit"][0] == name and target is not None:
                dealt: dict[tuple[str, int | None], int] = getattr(self.book, "dealt", {})
                self.wounds[target] = (t, dealt.get((name, target), 0))
        for r in self.of("concentrate"):
            if direct:
                self.concentrated_until = t + r["concentrate"]
        if len(self.wounds) > 100:          # targets long dead
            self.wounds = dict(sorted(self.wounds.items(), key=lambda kv: kv[1])[-50:])

    def concentrated(self, now: float) -> bool:
        return now < self.concentrated_until

    def waiting(self, now: float) -> set[str]:
        """Skills a talent wants right after another and no other time (then, wait): held until that one
        is cast. Not while the bot can't press the other one (kept for emergencies, on a page that can't
        be turned to): they would wait for ever."""
        out: set[str] = set()
        for r in self.of("then"):
            if not r.get("wait"):
                continue
            a, b = r["then"]
            first = self.book.skill(a)
            if first is None or first.get("use") in ("never", "emergency"):
                continue
            if not self.book.can_flip and a not in {x["name"] for pg in self.book.pages(self.book.page())
                                                    for x in self.book.slots.get(pg, [])}:
                continue
            if self.primed.get(b, 0.0) < now:
                out.add(b)
        return out

    def _streak(self, t: float, crit: bool) -> None:
        """Critical hits in a row: enough of them prime the streak's skills."""
        self.streak = self.streak + 1 if crit else 0
        self.prime_streak(t + RESET_WINDOW)

    def prime_streak(self, until: float) -> None:
        """Enough critical hits in a row: the streak's skills are primed until then, and the
        class's module hears of it (Blazing Combo frees the Elf's channels)."""
        for rule in self.rules:
            if rule["kind"] == "streak" and self.streak >= rule["streak"][0]:
                for name in rule["streak"][1]:
                    self.primed[name] = until
                if self.chain is not None:
                    self.chain.streak_primed()
                self.streak = 0

    def is_on(self, skill: str, target: int | None, now: float, lasts: float) -> bool:
        t = self.book.landed.get((skill, target))
        return t is not None and now - t < lasts

    # ---------------------------------------------------------------- timing
    def gcd_factor(self, now: float) -> float:
        """The global cooldown runs this much of its usual length now."""
        f = 1.0
        if self.last:
            for r in self.of("gcd"):
                if r["gcd"][0] == self.last[0]:
                    f = min(f, r["gcd"][1])
        if now < self.fast_until:
            f = min(f, min(r["fast"][2] for r in self.of("fast")))
        return f

    def odd_gap(self, prev_name: str, prev_t: float) -> bool:
        """A gap after a skill that shortens the global cooldown says nothing about its usual
        length: leave it out of the measuring."""
        return (any(r["gcd"][0] == prev_name for r in self.of("gcd"))
                or prev_t < self.fast_until)

    def cd_less(self, name: str) -> float:
        return sum(r["cd_less"][1] for r in self.of("cd_less") if r["cd_less"][0] == name)

    def weight(self, s: Skill) -> float:
        return 1.0 + self.bonus.get(s["name"], 0) / 100.0

    # ---------------------------------------------------------------- choosing
    def release_ready(self, rule: Rule, elements: int | None) -> bool:
        """Enough built for this release: the T key's reading, else what our casts built."""
        return (elements if elements is not None else self.built) >= rule.get("at", 1)

    def _primed_pick(self, ok: Callable[[str], Skill | None], now: float) -> Skill | None:
        """Return the highest priority primed skill that is ready, skipping Fire Impact if it critted first."""
        for name, until in sorted(self.primed.items(), key=lambda kv: -kv[1]):
            if until < now:
                self.primed.pop(name, None)
            elif ok(name):
                if self.chain is not None and self.chain.blocks_primed(name):
                    continue
                return ok(name)
        return None

    def _opened_pick(self, ok: Callable[[str], Skill | None], target: dict[str, Any], now: float) -> Skill | None:
        """The skill for a target a critical hit opened (after_crit), while that lasts and the target has
        HP enough left (worth). One still running takes the bonus as it is: no second cast."""
        tid = target.get("id")
        wound = self.wounds.get(tid) if isinstance(tid, int) else None
        if wound is None:
            return None
        opened_at, took = wound
        left: float | None = target.get("hp")
        for r in self.of("after_crit"):
            skill, lasts = r["after_crit"][1], r.get("lasts", 15.0)
            if left is not None and left < r.get("worth", 0) * took:
                continue
            if now - opened_at < lasts and ok(skill) and not self.is_on(skill, tid, now, lasts - ON_MARGIN):
                return ok(skill)
        return None

    def pick(self, skills: Iterable[Skill], target: dict[str, Any], now: float, in_range: Callable[[Skill], bool],
             elements: int | None) -> Skill | None:
        """The skill a combo wants pressed now, from skills (ready, affordable, on our keys), or
        None. target = the monster we fight; elements = fire elements the T key reported."""
        released = {r["release"][0] for r in self.of("release")}     # pressed just before its channel (combat)
        have = {s["name"]: s for s in skills if s["name"] not in released and in_range(s)}
        tid = target.get("id")

        def ok(name: str) -> Skill | None:
            return have.get(name)

        own = self.chain.pick(ok, now) if self.chain is not None else None
        if own:
            return own

        primed = self._primed_pick(ok, now)
        if primed:
            return primed
        for r in self.of("release"):
            skill, _builders = r["release"]
            if self.release_ready(r, elements) and ok(skill):
                return ok(skill)
        for r in self.of("while_on"):
            skill, debuff = r["while_on"]
            if not ok(skill) or not self.is_on(debuff, tid, now, r.get("lasts", 15.0)):
                continue
            if r.get("once") and self.book.landed.get((skill, tid), 0) >= self.book.landed[(debuff, tid)]:
                continue              # already cast into this one
            if r.get("lance") and not self.book.ready_by(r["lance"], now + 2.0 * self.book.gcd() + 1.0):
                continue              # the skill it sets up couldn't follow in time
            return ok(skill)
        opened = self._opened_pick(ok, target, now)
        if opened:
            return opened
        for r in self.of("keep"):
            skill = r["keep"]
            if ok(skill) and not self.is_on(skill, tid, now, r.get("lasts", 0) - ON_MARGIN):
                return ok(skill)
        return None

    def before(self, choice: Skill | None, skills: Iterable[Skill], in_range: Callable[[Skill], bool]) -> Skill | None:
        """Swap in the skill that should go just before the chosen one."""
        if not choice:
            return choice
        for r in self.of("before"):
            first, bigs = r["before"]
            if choice["name"] in bigs:
                f = next((s for s in skills if s["name"] == first and in_range(s)), None)
                if f:
                    return f
        return choice

    def filler(self, choice: Skill | None, skills: Iterable[Skill], in_range: Callable[[Skill], bool]) -> Skill | None:
        """A filler in place of the base attack."""
        if not choice or choice.get("role") != "base_attack":
            return choice
        for r in self.of("filler"):
            f = next((s for s in skills if s["name"] == r["filler"] and in_range(s)), None)
            if f:
                return f
        return choice

    def tell(self, log: Callable[[str], object]) -> None:
        if self.rules:
            log(_("combos: {list}", list="; ".join(self.lines())))
        if self.missing_crit:
            log(_("combos that start on a critical hit wait for the new agent: {list}",
                  list="; ".join(describe(r) for r in self.missing_crit)))
