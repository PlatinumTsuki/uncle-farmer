"""The Elf's fire: its talent rules, the chain module its class profile attaches to the combo
engine, and the free channel Blazing Combo gives a skill book (which one, how it is pressed and
kept, Ignition before it). The Elf's class profile (classplay) attaches the last two, and
everything here is the Elf's alone; combat.py, the fight and the walk only ask at fixed points."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol

from .. import applog
from ..clock import clock_for
from ..i18n import _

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
CHANNEL_RETRIES = 2        # a free channel no press of which cast is pressed again this often
FREE_MARGIN = 0.3          # ... and pressed for this much less than the global cooldown (free_burst_time)
REPORT_SLACK = 0.5         # a cast report stamped this little before a press on a walk is still its answer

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
        fire = getattr(self.engine.book, "fire", None)       # (a test's book may hold a stand-in)
        return BLAZING_STORM if getattr(fire, "last_pack_size", 1) >= 2 else PYROBLAST

    def ignition_before(self, planned: Skill, elements: int | None) -> bool:
        """Ignition spends fire elements on the channel the combat picker already chose."""
        e = self.engine
        return (unpenalized(planned, self.available_to_channel_without_penalty)
                and any(rule["release"][0] == IGNITION and e.release_ready(rule, elements) for rule in e.of("release")))


def unpenalized(skill: Skill, available: bool) -> bool:
    return available and skill.get("name") in CHANNEL_SKILLS


class _ChannelView(Protocol):
    def first(self, role: str, /) -> Skill | None: ...


class View(_ChannelView, Protocol):
    """What the free channel sees of one pick (combat._PickView)."""

    skills: list[Skill]
    me: dict[str, Any]
    target: dict[str, Any]
    up: int
    pack: int

    def area_hits(self, s: Skill) -> int: ...
    def in_range(self, s: Skill) -> bool: ...


class ElfFire:
    """The Elf's free channel in one skill book, made by its class profile (classplay fire) for a
    book of that class, combos on or off. A channel Blazing Combo has freed is instant and ready:
    the pack says which one (Pyroblast on one monster, Blazing Storm on more), Ignition goes just
    before it, it is pressed for less than a global cooldown, and given back when nothing cast it.
    What the critical hits have set up is the chain's (ElfChain) while there is one, else kept
    here."""

    def __init__(self, book: SkillBook) -> None:
        self.book = book
        self._pending_channelling = False
        self._available_to_channel_without_penalty = False
        self._saving_pyroblast_for_next = False
        self.last_pack_size = 1       # the monsters the freed channel is chosen by (_channel_pack)
        self.channel_retries = 0      # times the free channel of now was given back after a burst that cast nothing
        self.channel_due = 0.0        # when such a channel is given back, no report of its cast still to come (0: none)
        self.round_press: tuple[str, float, int | None] | None = None   # (name, when, our id): on a walk round a boss

    # ---------------------------------------------------------------- the chain's state
    @property
    def chain(self) -> ElfChain | None:
        """The combo module of this book, while combos are on."""
        return getattr(getattr(self.book, "combos", None), "chain", None)    # (a test's book may hold a stand-in)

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

    def under_way(self) -> bool:
        """One critical hit landed (Fire Impact for the second), or a channel is freed: the chain's
        choice goes before the skills the player set to Whenever it's ready."""
        return self.pending_channelling or self.available_to_channel_without_penalty

    def unpenalized(self, s: Skill) -> bool:
        """The skill is a channel freed of its channel just now: instant and ready, with the range
        it always has."""
        return unpenalized(s, self.available_to_channel_without_penalty)

    def restricted(self, s: Skill) -> bool:
        """A channel a combo hasn't freed: never pressed as it is, unless the player has them cast so
        (plain) and our MP, as last read, pays for it: one it can't would only be refused after its whole
        casting time."""
        if s["name"] not in CHANNEL_SKILLS or self.available_to_channel_without_penalty:
            return False
        magic: tuple[float, float] | None = getattr(getattr(self.book, "b", None), "heal_magic", None)
        return not self.plain() or (magic is not None and magic[0] < float(s.get("mana") or 0))

    # ---------------------------------------------------------------- without Blazing Combo, on request
    def plain(self) -> bool:
        """The player's ticked box (elf_plain_channels), and talents read that don't have Blazing Combo:
        Pyroblast and Blazing Storm are then ordinary channels, cast through their casting time. With the
        talent, or with the talents not read, nothing changes."""
        book = self.book
        p: dict[str, Any] = getattr(getattr(book, "b", None), "p", {})       # (a test's stand-in book has none)
        return bool(p.get("elf_plain_channels")) and book.talents_known and BLAZING_COMBO not in book.talents

    def plain_channel(self, s: Skill) -> bool:
        return s["name"] in CHANNEL_SKILLS and self.plain()

    def plain_pick(self, v: View) -> Skill | None:
        """The channel to cast as it is (plain): Blazing Storm when it would hit two monsters or more, else
        Pyroblast, when the pick has it (ready, within our MP, and no monster's swing would break it).
        The pick's own damage choice is left neither of them: a channel does less for its time than an
        ordinary attack, so it would never take Pyroblast, and Blazing Storm only on three."""
        if not self.plain():
            return None
        storm = next((s for s in v.skills if s["name"] == BLAZING_STORM), None)
        self.last_pack_size = v.area_hits(storm) if storm is not None else 1
        name = BLAZING_STORM if self.last_pack_size >= 2 else PYROBLAST
        choice = next((s for s in v.skills if s["name"] == name and v.in_range(s)), None)
        v.skills[:] = [s for s in v.skills if s["name"] not in CHANNEL_SKILLS]
        return choice

    # ---------------------------------------------------------------- the book read again
    def combos_taken(self) -> None:
        """The book's combos were taken for the skills now on keys: with none, or without Blazing
        Combo, no channel is freed any more."""
        chain = self.chain
        if chain is None:
            self._pending_channelling = self._available_to_channel_without_penalty = False
            self._saving_pyroblast_for_next = False
            self.channel_due = 0.0
        elif not chain.has_talent(BLAZING_COMBO):
            chain.reset_chain()           # no Blazing Combo any more: no channel is freed
            self.channel_due = 0.0

    def tell_left_out(self, say: Callable[..., None]) -> None:
        """A channel that only Blazing Combo frees is never pressed without it, whatever its use is set
        to: said when the skills are read, so that "Whenever it's ready" isn't believed."""
        chain = self.chain
        if (chain is not None and chain.has_talent(BLAZING_COMBO)) or self.plain():
            return
        for row in self.book.slots.values():
            for x in row:
                if x["name"] in CHANNEL_SKILLS and x.get("use") == "ready":
                    say(_("{skill} is left out although set to Whenever it's ready: it is only cast "
                          "with the Blazing Combo talent and \"Use the combos of the activated talents\" "
                          "ticked", skill=x["name"]), speak=True)

    # ---------------------------------------------------------------- choosing
    def freed_pick(self, v: View, skills: list[Skill], wanted: list[Skill]) -> Skill | None:
        """The channel a combo freed, to press now: the one the pack calls for (ElfChain.channel_name),
        the other one left out of this pick; None with no channel freed. With no Blazing Storm to press
        and a dying target with others round it, the freed Pyroblast is kept for the next. Every pick
        comes here first, to count the pack."""
        self.last_pack_size = self._channel_pack(v)
        chain = self.chain
        if chain is None or not self.available_to_channel_without_penalty:
            return None
        required = chain.channel_name()
        skills[:] = [s for s in skills if s["name"] not in CHANNEL_SKILLS or s["name"] == required]
        wanted[:] = [s for s in wanted if s["name"] not in CHANNEL_SKILLS or s["name"] == required]
        channel = chain.channel_pick(lambda name: next((s for s in skills
                                                        if s["name"] == name and v.in_range(s)), None))
        if channel and v.pack >= 2 and self._lacks_storm(v):
            channel = self.adjust(channel, v.target, v)
        return channel

    def _lacks_storm(self, v: View) -> bool:
        """No Blazing Storm for the bot to press: on no key, set to Never, or on a page that can't be
        turned to. The freed channel is then Pyroblast, whatever the pack."""
        book = self.book
        storm = next((s for pg in book.pages(v.up) for s in book.slots.get(pg, [])
                      if s["name"] == BLAZING_STORM), None)
        return storm is None or not book.allowed(storm, book.low_hp(v.me))

    def _channel_pack(self, v: View) -> int:
        """The monsters the freed channel is chosen by (ElfChain.channel_name): those Blazing Storm
        would hit, counted by its shape as for any area skill (an arc 20 yards out, 180 degrees wide).
        With no Blazing Storm to press (_lacks_storm), one. With no chain: the pack."""
        if self.chain is None:
            return v.pack
        if self._lacks_storm(v):
            return 1
        storm = self.book.skill(BLAZING_STORM)
        return v.area_hits(storm) if storm is not None else 1

    def adjust(self, choice: Skill | None, target: dict[str, Any], v: _ChannelView) -> Skill | None:
        """The choice, or an ordinary attack in place of a channel a dying target would waste."""
        return adjust_pyroblast_target(self, choice, v, lambda: pyroblast_wasted_on(self.book, target, v))

    def other_channel(self, choice: Skill) -> bool:
        """The choice is the channel the pack doesn't call for: not pressed. Not so for one cast as it
        is (plain): the pick chose it (plain_pick), or the player's "Whenever it's ready"."""
        chain = self.chain
        return (choice["name"] in CHANNEL_SKILLS and chain is not None and not self.plain()
                and choice["name"] != chain.channel_name())

    def release_first(self, choice: Skill, release: Skill, now: float, in_range: Callable[[Skill], bool],
                      target_check: Callable[[Skill], bool] | None) -> Skill | None:
        """Ignition (release) just before the freed channel chosen: the one to press now, Ignition or
        choice as it is; None when the target no longer takes it. Ignition primes the channel."""
        book, chain = self.book, self.chain
        if (not book.combos or chain is None or not in_range(release)
                or (book.b.p.get("points_key") and book.points(now) is None)
                or not chain.ignition_before(choice, book.points(now))
                or not (release["page"] == choice["page"] or book.bring(release["page"]))):
            return choice
        if release["page"] != choice["page"] and target_check is not None and not target_check(choice):
            return None
        for channel in CHANNEL_SKILLS:
            book.combos.primed.pop(channel, None)
        book.combos.primed[choice["name"]] = float("inf")
        return release

    # ---------------------------------------------------------------- pressing and keeping it
    def on_press(self, name: str) -> None:
        """A press of a channel takes the permission; restore_channel gives it back."""
        if name in CHANNEL_SKILLS:
            self.available_to_channel_without_penalty = False
            if self.book.combos:
                for channel in CHANNEL_SKILLS:
                    self.book.combos.primed.pop(channel, None)

    def press_wait(self, now: float) -> float:
        """Seconds the freed channel waits: it is instant, but not before the global cooldown of a
        press still unreported is over (SkillBook.ready_in)."""
        if not self.available_to_channel_without_penalty:
            return 0.0
        book = self.book
        gcd = book.gcd() * (book.combos.gcd_factor(now) if book.combos else 1.0)
        return max((t + gcd - now for name, t in book.pending.items()
                    if name not in book.class_play.releases and not (book.skill(name) or {}).get("no_gcd")),
                   default=0.0)

    def heard(self, name: str, was_free: bool) -> None:
        """One of our casts, after the combos heard it (was_free: a channel was freed before it). A
        free channel cast, or newly freed, starts its count of tries again, and none is waiting to be
        given back any more."""
        if name in CHANNEL_SKILLS or (not was_free and self.available_to_channel_without_penalty):
            self.channel_retries = 0
            self.channel_due = 0.0

    def free_burst_time(self) -> float:
        """How long to keep pressing a channel a combo freed of its channel. It is instant, and pressed
        for less than the global cooldown its own cast starts, so a second one, channelled, can't follow."""
        from .combat import BURST_GAP, BURST_MAX
        book = self.book
        now = clock_for(book.b).time()
        gcd = book.gcd() * (book.combos.gcd_factor(now) if book.combos else 1.0)
        return min(BURST_MAX, max(BURST_GAP, gcd - FREE_MARGIN))

    def restore_channel(self, name: str) -> None:
        """No press of the free channel cast (a stun, a silence, the monster gone): the game still holds
        it, and pressing had taken it from us. Given back, CHANNEL_RETRIES times at most, and only when
        no report of it has come PENDING_CAST_WINDOW after the press (give_back): on a lagging game it
        was cast all the same, and pressed again then it would be channelled."""
        from .combat import PENDING_CAST_WINDOW
        book = self.book
        now = clock_for(book.b).time()
        again = self.channel_retries < CHANNEL_RETRIES
        if again:
            self.channel_retries += 1
            self.channel_due = book.pending.get(name, now) + PENDING_CAST_WINDOW
        applog.field({"kind": "free_channel", "who": getattr(book.b, "character", None),
                      "ms": int(now * 1000), "skill": name, "cast": False, "again": again})

    def give_back(self) -> None:
        """The wait restore_channel set is over and no report of the channel came: it is ours again."""
        if self.channel_due and clock_for(self.book.b).time() >= self.channel_due:
            self.channel_due = 0.0
            self.available_to_channel_without_penalty = True

    # ---------------------------------------------------------------- pressed by the fight and the walks
    # (the fight's burst, the presses on its walk to the next monster, the walk round a boss: a channel
    # of ours is only ever picked freed of its channel)
    def channel(self, name: str) -> bool:
        """A press of this skill is one of a free channel of ours (one cast as it is, plain, is not)."""
        return name in CHANNEL_SKILLS and not self.plain()

    def judged(self, s: Skill) -> Skill:
        """The channel as the checks between its presses see it: pressing took the permission from the
        book, and it is still one with no channel to wait for."""
        return dict(s, cast=None)

    def walk_gave_up(self, name: str, me_id: int | None) -> bool:
        """The walk to the next monster stops trying a press of the channel none of them cast: ours
        again (restore_channel waits for a late report of it first). True when such a report turned up
        just now: that shot is counted."""
        self.book.read_casts(me_id)
        if self.book.press_confirmed:
            return True
        self.restore_channel(name)
        return False

    def pressed_round_a_boss(self, name: str, now: float, me_id: int | None) -> None:
        """A skill pressed once on a walk round a boss: a channel of ours among them is kept in mind."""
        if self.channel(name):
            self.round_press = (name, now, me_id)

    def round_a_boss_over(self) -> None:
        """That walk is over. A channel pressed on it and not reported cast (a stun, a silence, out of
        reach) is ours again, for the fight we stand in to cast (restore_channel waits for a late report)."""
        held, self.round_press = self.round_press, None
        if held is None:
            return
        name, at, me_id = held
        self.book.read_casts(me_id)
        if self.book.used.get(name, -math.inf) < at - REPORT_SLACK:
            self.restore_channel(name)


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


def adjust_pyroblast_target(fire: ElfFire, choice: Skill | None, v: _ChannelView,
                           wasted_on: Callable[[], bool]) -> Skill | None:
    """Avoid casting Pyroblast or Blazing Storm on a nearly dying target, falling back to normal attack.
    A Blazing Storm that would hit two or more (fire.last_pack_size) goes all the same."""
    if choice and choice["name"] in CHANNEL_SKILLS:
        if (choice["name"] == PYROBLAST or fire.last_pack_size < 2) and wasted_on():
            fire.saving_pyroblast_for_next = True
            alt = v.first("base_attack") or v.first("single_target")
            if alt and alt["name"] not in CHANNEL_SKILLS:
                return alt
        else:
            fire.saving_pyroblast_for_next = False
    return choice
