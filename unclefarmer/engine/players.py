"""A player, or a player's pet, whose cast struck us: said once a minute for each (say_player_attacks),
and, when the character's settings ask for it, left for town by the way a lost fight is
(leave_on_player_attack, FarmingMixin._flee). Both are off unless ticked: then nothing here reads or does
anything.

The game's cast reports name the caster (an id of 0 or more is a player or a player's pet, monsters and
guards are under 0) and say what each cast did to us: result & 7 is 2 for a dodge and 6 for a heal,
& 16 marks a heal over time. A strike is a dodge, or damage: a heal or a buff is none."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..i18n import _
from . import dodges, dungeonhold, hazards
from .botparts.base import LosingFight

if TYPE_CHECKING:
    from .bot import Bot

SAID_AGAIN = 60.0       # s: one attacker is said once a minute
LEAVE_WITHIN = 10.0     # s: a strike older than this is no reason to leave any more
PET_OF = " belongs to "
HEAL, HEAL_OVER_TIME = 6, 16


@dataclass
class Attacks:
    """What is held about the players who struck us (bot.player_attacks)."""
    names: dict[int, str] = field(default_factory=dict[int, str])    # id -> name, as last seen
    said: dict[str, float] = field(default_factory=dict[str, float])  # name (or id) -> when last said
    newest: float = 0.0                                              # the newest strike acted on (the cast's time)
    leave: tuple[str, float] | None = None                           # (who, when): to leave for


def wanted(p: dict[str, Any]) -> bool:
    return bool(p.get("say_player_attacks") or p.get("leave_on_player_attack"))


def state(bot: Bot) -> Attacks:
    got = bot.__dict__.get("player_attacks")
    if not isinstance(got, Attacks):
        got = bot.__dict__["player_attacks"] = Attacks()
    return got


def strikes_us(result: int, amount: int) -> bool:
    """A hit row that struck: dodged or took something, never a heal."""
    if result & HEAL_OVER_TIME or result & 7 == HEAL:
        return False
    return result & 7 == dodges.DODGED or amount > 0


def struck_by(casts: Sequence[dict[str, Any]], me_id: int, pets: set[int]) -> list[tuple[int, float]]:
    """(caster, when) of the casts of players and their pets that struck us: our own casts and our own
    pets' aside."""
    out: list[tuple[int, float]] = []
    for c in casts:
        caster = c.get("caster")
        if not isinstance(caster, int) or caster < 0 or caster == me_id or caster in pets:
            continue
        rows: list[list[int]] = c.get("hits") or []
        if any(len(h) >= 3 and h[0] == me_id and strikes_us(h[1], h[2]) for h in rows):
            out.append((caster, float(c.get("t") or 0) / 1000.0))
    return out


def name_of(st: Attacks, seen: Sequence[dict[str, Any]] | None, caster: int) -> str | None:
    """The player's name: as in sight now, else as seen before; a pet's is its owner's."""
    for e in seen or ():
        if e.get("id") == caster and e.get("kind") == "player":
            name = " ".join(str(e.get("name") or "").split())
            name = name.split(PET_OF, 1)[-1]
            if name:
                st.names[caster] = name
            break
    return st.names.get(caster)


def note(bot: Bot, casts: Sequence[dict[str, Any]], me_id: int | None, pets: set[int],
         seen: Sequence[dict[str, Any]] | None) -> None:
    """The casts just read (Bot._read_attackers): say who strikes us, and keep whom to leave for."""
    if me_id is None or not wanted(bot.p):
        return                      # (our own id not read yet: no telling which cast struck us)
    found = struck_by(casts, me_id, pets)
    if not found:
        return
    st, now, newest = state(bot), bot.clock.time(), 0.0
    for caster, cast_at in found:
        who = name_of(st, seen, caster)
        key = who or str(caster)
        if bot.p.get("say_player_attacks") and now - st.said.get(key, -SAID_AGAIN) >= SAID_AGAIN:
            st.said[key] = now
            bot.log(_("{name} is attacking you", name=who) if who else _("a player is attacking you"), speak=True)
        if bot.p.get("leave_on_player_attack") and cast_at > st.newest and not _teammate(bot, who):
            st.leave = (who or _("a player"), now)
        newest = max(newest, cast_at)
    st.newest = max(st.newest, newest)      # (the same casts, read again, are no new strike)


def _teammate(bot: Bot, who: str | None) -> bool:
    """A teammate the bot knows of: a blow of theirs (an area skill in the all PK mode) sends nobody away."""
    return bool(who) and str(who).lower() in getattr(bot, "team_names", set[str]())


def check(bot: Bot) -> None:
    """From look_after, in every loop: read the casts (attackers() keeps them fresh for half a second) and
    leave for town when a player's strike asks for it. Raises LosingFight, as a lost fight does, only
    where that may be answered (may_leave): on the farm's own map, never in a dungeon or a wedding hall."""
    if not wanted(bot.p) or hazards.leaving(bot) or hazards.handed_over(bot):
        return
    bot.attackers()
    st = state(bot)
    if st.leave is None:
        return
    (who, at), st.leave = st.leave, None
    if not bot.p.get("leave_on_player_attack") or bot.clock.time() - at > LEAVE_WITHIN or not bot.may_leave():
        return
    farm = getattr(bot, "farming_on", None)
    if farm is None or dungeonhold.kept(farm) is not None:
        return
    bot.__dict__["fled_from"] = who
    raise LosingFight()
