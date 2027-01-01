"""The Elf's fire combos: its talent rules, the chain module its class profile attaches to the
combo engine, and channeling decisions."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from .combat import SkillBook
    from .combos import Combos, Rule, Skill


PYROBLAST = "Pyroblast"
BLAZING_STORM = "Blazing Storm"
FIRE_IMPACT = "Fire Impact"
IGNITION = "Ignition"
BLAZING_COMBO = "Blazing Combo"
FLAME_COMBO = "Flame Combo"
CHANNEL_SKILLS = (BLAZING_STORM, PYROBLAST)
ELF_ATTACKS = ("Fireball", FIRE_IMPACT, "Fire Surge", *CHANNEL_SKILLS, IGNITION, "Sear", "Magma", "Dragon's Breath")
RELEASE_AT = 5  # fire elements Ignition waits for: all of them (measured 2026-12-10: 5 burn far more than 3, no kill lost)
FIRE_ELEMENT_CAP = 5

ELF_RULES: tuple[Rule, ...] = (
    {"talent": None, "release": (IGNITION, (PYROBLAST, BLAZING_STORM)), "at": RELEASE_AT, "cap": FIRE_ELEMENT_CAP},
    {"talent": FLAME_COMBO, "reset": ("Fireball", FIRE_IMPACT), "prime": False},
    {"talent": BLAZING_COMBO, "streak": (2, CHANNEL_SKILLS)},
)


class ElfChain:
    """The Elf's fire chain, attached to the shared combo engine by the Elf's class profile
    (classplay module). Blazing Combo: two critical hits in a row - the second often Fire
    Impact's, which always crits - let the next Pyroblast or Blazing Storm go without its channel
    penalty; Ignition spends the fire elements those channels made. The engine keeps what every
    class's combos share (primed skills, the critical streak, the fire elements built) and calls
    this at fixed points: a cast, the streak primed, a pick, a primed skill to press."""

    def __init__(self, engine: Combos) -> None:
        self.engine = engine
        self.pending_channelling = False
        self.available_to_channel_without_penalty = False
        self.fire_impact_crit = False
        self.saving_pyroblast_for_next = False

    def has_talent(self, name: str) -> bool:
        return name in self.engine.talents

    def on_cast(self, name: str, t: float, attack: bool, crit: bool) -> bool:
        """One of our casts: the chain's pending channel and channel permission. True when the
        chain handled the critical streak itself (the engine then leaves it alone)."""
        e = self.engine
        cls = getattr(e.book, "cls", None)
        is_elf = cls == "Elf" or name in ELF_ATTACKS
        if not (is_elf and attack):
            return False
        if not self.has_talent(BLAZING_COMBO):
            return False
        if name in CHANNEL_SKILLS:
            self.saving_pyroblast_for_next = False
            for channel in CHANNEL_SKILLS:
                e.primed.pop(channel, None)
            self.available_to_channel_without_penalty = False
            self.fire_impact_crit = False
            self.pending_channelling = crit
            e.streak = int(crit)
            return True
        if self.available_to_channel_without_penalty:
            # Channeling already unlocked: preserve permission until Pyroblast/Blazing Storm is cast
            return True
        was_pending = self.pending_channelling
        had_fire_impact_crit = self.fire_impact_crit
        saving = self.saving_pyroblast_for_next
        if crit:
            if was_pending or had_fire_impact_crit:
                # 2nd crit landed! Unlocks channeling without penalty (whether Fire Impact or fallback normal skill)
                self.pending_channelling = False
                self.available_to_channel_without_penalty = True
                self.fire_impact_crit = False
                self._grant_channeling(t)
                return True
            elif name == FIRE_IMPACT:
                # Fire Impact crits first: cannot loop into itself, wait for another skill to crit
                self.fire_impact_crit = True
                self.pending_channelling = False
                e.streak = 1
                e.primed.pop(FIRE_IMPACT, None)
                return True
            else:
                # First crit of another skill: sets pending_channelling to True (primes Fire Impact)
                if not saving:
                    self.pending_channelling = True
                    e.streak = 1
                return True
        else:
            # Non-crit (miss or normal hit)
            if was_pending or had_fire_impact_crit or name == FIRE_IMPACT:
                # Follow-up attack missed or hit normally (did not crit): whole sequence restarts
                self.pending_channelling = False
                self.available_to_channel_without_penalty = False
                self.fire_impact_crit = False
                e.streak = 0
            return True

    def _grant_channeling(self, t: float) -> None:
        e = self.engine
        e.streak = 2
        until = float("inf") if self.has_talent(BLAZING_COMBO) else t + e.reset_window
        e.prime_streak(until)

    def streak_primed(self) -> None:
        """The engine primed the streak's channels: with Blazing Combo they go without penalty."""
        if self.has_talent(BLAZING_COMBO):
            self.available_to_channel_without_penalty = True
            self.pending_channelling = False
            self.fire_impact_crit = False

    def reset_chain(self) -> None:
        """Reset pending channeling state, channel permissions, and critical streak."""
        self.pending_channelling = False
        self.available_to_channel_without_penalty = False
        self.fire_impact_crit = False
        self.saving_pyroblast_for_next = False
        self.engine.streak = 0
        for channel in CHANNEL_SKILLS:
            self.engine.primed.pop(channel, None)

    def channeling_restricted(self, skill: Skill) -> bool:
        """Blazing Combo gates the channeling skills until the two-crit sequence completes."""
        return (self.has_talent(BLAZING_COMBO) and skill["name"] in CHANNEL_SKILLS
                and not self.available_to_channel_without_penalty)

    def pick(self, ok: Callable[[str], Skill | None], now: float) -> Skill | None:
        """The chain's own choice before the engine's: the unlocked channel, else Fire Impact
        for the second critical hit."""
        if self.available_to_channel_without_penalty:
            return self.channel_pick(ok)
        if self.pending_channelling and (fire_impact := ok(FIRE_IMPACT)):
            return fire_impact
        return self.channel_pick(ok)

    def blocks_primed(self, name: str) -> bool:
        """A primed skill the chain holds back: Fire Impact after its own critical hit, a channel
        before the permission or that isn't the one the pack calls for."""
        return ((name == FIRE_IMPACT and self.fire_impact_crit)
                or (name in CHANNEL_SKILLS and (not self.available_to_channel_without_penalty
                                               or name != self.channel_name())))

    def channel_pick(self, ok: Callable[[str], Skill | None]) -> Skill | None:
        """Channeling priority without penalty: packs require Blazing Storm, single target requires Pyroblast."""
        if not self.available_to_channel_without_penalty:
            return None
        return ok(self.channel_name())

    def channel_name(self) -> str:
        """Keep an Ignition setup committed to its channel; otherwise choose by pack size."""
        primed = [name for name in CHANNEL_SKILLS if name in self.engine.primed]
        if len(primed) == 1:
            return primed[0]
        return BLAZING_STORM if getattr(self.engine.book, "_last_pack_size", 1) >= 2 else PYROBLAST

    def ignition_before(self, planned: Skill, elements: int | None) -> bool:
        """Ignition spends fire elements on the channel the combat picker already chose."""
        e = self.engine
        return (unpenalized(planned, self.available_to_channel_without_penalty)
                and any(rule["release"][0] == IGNITION and e.release_ready(rule, elements) for rule in e.of("release")))


def unpenalized(skill: Skill, available: bool) -> bool:
    return available and skill.get("name") in CHANNEL_SKILLS


class _ChannelView(Protocol):
    def first(self, role: str, /) -> Skill | None: ...


def pyroblast_wasted_on(book: SkillBook, target: dict[str, Any], v: _ChannelView) -> bool:
    """True if Pyroblast should not be used on the current monster because it is already
    dying or expected to die from remaining normal attacks."""
    hp = target.get("hp")
    if hp is None or hp <= 0:
        return True
    if hasattr(book, "downed") and target.get("id") in book.downed:
        return True
    if hp == target.get("maxhp"):
        return False
    base = v.first("base_attack") or v.first("single_target")
    if base:
        weight = book.combos.weight(base) if book.combos else 1.0
        base_damage = (base.get("attack") or 0) * weight
        if base_damage > 0 and hp <= base_damage:
            return True
    return False


def adjust_pyroblast_target(book: SkillBook, choice: Skill | None, v: _ChannelView,
                           wasted_on: Callable[[], bool]) -> Skill | None:
    """Avoid casting Pyroblast or Blazing Storm on a nearly dying target, falling back to normal attack.
    A Blazing Storm that would hit two or more (the book's _channel_pack) goes all the same."""
    if choice and choice["name"] in CHANNEL_SKILLS:
        if (choice["name"] == PYROBLAST or getattr(book, "_last_pack_size", 1) < 2) and wasted_on():
            book.saving_pyroblast_for_next = True
            alt = v.first("base_attack") or v.first("single_target")
            if alt and alt["name"] not in CHANNEL_SKILLS:
                return alt
        else:
            book.saving_pyroblast_for_next = False
    return choice
