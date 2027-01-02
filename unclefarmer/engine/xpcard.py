"""Experience cards: one running while we farm, paused while we are away from the monsters.

What the game does (hand recordings 2026-11-11):
  - The cards are bag items, "<n>x experience acceleration card" for n = 1.3, 1.5, 1.75, 2, 2.5
    and 3 (a 1.3x shows on the character sheet as "30% EXP bonus"); using one is the ordinary use
    of a bag item (OUT op=18 with its uid), and it runs for 30 minutes.
  - While one runs, the character sheet carries an entry "30% EXP bonus; press to pause" with
    "28 minutes 55 seconds remaining"; a paused one reads "Paused; press to resume". No entry: no
    card. Agent 60 reads it into the sheet (exp_bonus, exp_paused, exp_seconds).
  - Pressing the entry pauses or resumes the card: both send the same one packet, which agent 60's
    `xpbonus pause|resume` sends only when a fresh sheet shows the card the other way. The game
    asks "are you sure" before a pause because a pause costs one minute of the card, and a pause
    is invalid in a dungeon.

So, with the Character settings' ticks:
  - xp_cards: on the farm, a card is kept running: a paused one is resumed, and when none runs
    a card of a kind the player ticked is used, the strongest of them in the bag first - ticked
    kinds only, never another (the strong ones are kept for when the player wants them), so a
    player can finish a 2x and then burn the small cards looted on the way. None of them in the
    bag: farming goes on without a card. None ticked: no card is ever used (a paused one is still
    resumed with the pause tick).
  - xp_card_pause: a running card is paused whenever a farming run travels to another map (to
    town for potions or repairs, back after a death, home at the end), the moment the game puts
    us out of a dungeon (farming, or following a player), and when the run ends; it runs again
    once farming starts on the farm (with either tick on). Never in a dungeon, and not with less
    than MIN_LEFT seconds left: the pause would cost more than it keeps.
Whatever fails is said once and tried again after a rest; it never turns itself off for the run.

Dungeons (told by a player who farms them, 2026-11-28):
  - The game runs a paused card again by itself the moment we enter any dungeon, so nothing is
    pressed for it at the door or inside (a resume at the door only spent the card on the walk in).
  - An experience dungeon's experience comes from its kills: with no card running, a ticked one is
    used at the first look inside - the waits between looks are cleared on the way in.
  - Any other dungeon gives its experience only when its end chest is opened ("Treasure chest
    belongs to <us>", engine/dungeonhold.py): no new card while it is farmed, and with none
    running, a ticked one is used just before that chest (before_chest).
  - The card can't be paused inside; it is paused as soon as the game has put us out (left_dungeon).

A sheet with no card on it is not always the truth. Inside a dungeon, where a pause is invalid, the
sheet showed no card while one ran (two players' nights, 2026-11-19 and -20, in Scorpion Cave):
the bot used a card a minute, 14 and 15 of them, and the game added each one's half hour to the
card running (400 minutes left on leaving). So a card used that the sheet doesn't show blocks any
other for CARD_SECONDS, and in a dungeon "no card" is not believed while the last card seen (on a
sheet that showed one) is paused or still has time left.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from .. import atlas
from ..i18n import _

if TYPE_CHECKING:
    from .bot import Bot

AGENT = 60                # the agent that reads the card off the sheet and sends `xpbonus`
INSIDE_AGENT = 74         # the agent that reads it inside a dungeon too (its entry is worded otherwise there)
CARD = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*x\s+experience acceleration card\s*$", re.I)
LOOK_EVERY = 20.0         # seconds between looks at the card while farming
FRESH = 10                # seconds old a sheet may be for a pause or resume (the agent takes 15)
MIN_LEFT = 90             # seconds: a card this close to its end is not paused (a pause costs 60)
WAIT = 3.0                # seconds the sheet has to show a change
REST = 60.0               # seconds before trying again after something failed
CARD_SECONDS = 1800       # one card's time: the game adds it to a card already running
KINDS = (1.3, 1.5, 1.75, 2.0, 2.5, 3.0)   # the cards the game has, the ticks the Character settings offer


@dataclass
class Cards:
    """One run's experience card handling (b.xpcard)."""
    off: str = ""                 # why it can't work in this game ("" while it can)
    next_look: float = 0.0
    rest_until: float = 0.0
    used: int = 0                 # cards started this run
    paused: int = 0               # pauses this run
    resumed: int = 0
    until: float = 0.0            # when the card last seen running ends (clock time; 0: none seen)
    paused_seen: bool = False     # the last card seen was paused
    blind_until: float = 0.0      # a card used that the sheet didn't show: no other before this
    script_used: float | None = None   # a script's `use` spent a card no farm look has seen on a sheet since
    map: int | None = None        # the map of the last farm look: a dungeon entered since is looked at at once
    fresh_look: bool = False      # the next farm look reads a new sheet (just inside a dungeon)
    seen_outside: bool = False    # a sheet read outside a dungeon this run said what card there is
    said: set[str] = field(default_factory=lambda: set())   # reasons already logged once


def state(b: Bot) -> Cards:
    st: Cards | None = getattr(b, "xpcard", None)
    if st is None:
        st = Cards()
        b.xpcard = st
    return st


def unshown(b: Bot) -> bool:
    """Whether a card the bot used is still waited for: the sheet didn't show it, so "no card" on a
    sheet isn't the truth (Cards.blind_until)."""
    st: Cards | None = getattr(b, "xpcard", None)
    return st is not None and b.clock.time() < st.blind_until


def used_by_script(b: Bot) -> None:
    """A script's `use` spent a card. The farm's next looks may read a sheet from before it, or one that shows
    it late, so no other card is used until a newer sheet shows one, or for its half hour."""
    state(b).script_used = b.clock.time()


def wanted(p: dict[str, Any]) -> tuple[list[float], bool]:
    """(the strengths ticked to keep running, strongest first, [] for none; pause it while away)
    from the Character settings."""
    raw: Any = p.get("xp_cards") or []
    kinds = sorted({round(float(k), 2) for k in raw if isinstance(k, (int, float)) and k > 0}, reverse=True)
    return kinds, bool(p.get("xp_card_pause", False))


def name_of(kind: float) -> str:
    """"2x experience acceleration card" for 2.0: the card's name as the game writes it."""
    return "%gx experience acceleration card" % kind


def strength(name: str) -> float | None:
    """2.0 for "2x experience acceleration card", None for anything else."""
    m = CARD.match(name or "")
    return float(m.group(1)) if m else None


def cards_in(rows: list[dict[str, Any]]) -> list[tuple[float, str, int]]:
    """(strength, name, count) of the experience cards in a bag listing, weakest first (the order
    the Character settings list them in)."""
    out: dict[str, tuple[float, str, int]] = {}
    for r in rows:
        name = str(r.get("name") or "")
        s = strength(name)
        n = int(r.get("count") or 0)
        if s is None or n <= 0:
            continue
        key = name.strip().lower()
        had = out.get(key)
        out[key] = (s, name.strip(), n + (had[2] if had else 0))
    return sorted(out.values(), key=lambda c: (c[0], c[1]))


def card_of(sheet: dict[str, Any] | None) -> dict[str, Any] | None:
    """{"bonus", "paused", "seconds"} of the card on the sheet ({"bonus": 0} when none runs), or
    None when this sheet can't tell (no sheet, or an agent older than AGENT)."""
    if not sheet or "exp_bonus" not in sheet:
        return None
    left = int(sheet.get("exp_seconds", -1))
    if left >= 0 and not sheet.get("exp_paused"):
        left = max(0, left - int(sheet.get("age", 0)))   # a running card's time went on since the sheet
    return {"bonus": int(sheet.get("exp_bonus") or 0), "paused": bool(sheet.get("exp_paused")), "seconds": left}


def describe(card: dict[str, Any]) -> str:
    s = max(0, int(card.get("seconds", 0)))
    return _("{bonus}% more experience, {m} min {s} s left", bonus=card["bonus"], m=s // 60, s=s % 60)


def _once(b: Bot, st: Cards, key: str, line: str, speak: bool = False) -> None:
    if key not in st.said:
        st.said.add(key)
        b.log(line, speak=speak)


def _usable(b: Bot, st: Cards) -> bool:
    if st.off:
        return False
    version = int(getattr(b, "agent_version", 0) or 0)
    if version and version < AGENT:
        st.off = "old agent"
        b.log(_("experience cards need the game's agent {need} or newer (this game has {have}) - "
                "restart the game so the new agent loads", need=AGENT, have=version), speak=True)
        return False
    return True


def _sheet(b: Bot, fresh: bool) -> dict[str, Any] | None:
    """The last sheet, or a new one when fresh is asked and it is older than FRESH seconds."""
    sheet = b.refresh_sheet()
    if fresh and (not sheet or sheet.get("age", 999) > FRESH):
        sheet = b.refresh_sheet(force=True)
    return sheet


XP = "xp"                 # an experience dungeon: its kills give the experience
CHEST = "chest"           # any other dungeon: only its end chest gives the experience


def dungeon_map(mid: int | None) -> bool:
    """A dungeon's map: one the data calls a dungeon, or one the bot never leaves by itself
    (dungeonhold) - the experience dungeons whose maps are "instance" in the data too."""
    if mid is None:
        return False
    from . import dungeonhold
    return atlas.kind(mid) == "dungeon" or dungeonhold.kept(mid) == "dungeon"


def in_dungeon(b: Bot) -> bool:
    """Farming a dungeon, or standing in one."""
    return bool(getattr(b, "in_instance", False)) or dungeon_map(b.map_id())


def dungeon_kind(b: Bot) -> str | None:
    """XP or CHEST for the dungeon we are in, None outside one. A dungeon is CHEST only when it is
    one the bot keeps to (dungeonhold) and not one of the experience dungeons; anything else farmed
    as a dungeon gives its experience by its kills, as before."""
    if not in_dungeon(b):
        return None
    from . import dungeon, dungeonhold
    mid = b.map_id()
    if dungeonhold.kept(mid) == "dungeon" and dungeon.cave_of(mid) is None:
        return CHEST
    return XP


def _note(b: Bot, st: Cards, card: dict[str, Any] | None) -> None:
    """Remember the card a sheet shows. A sheet showing a card is believed anywhere; one showing
    none only outside a dungeon (inside, the sheet showed none while a card ran)."""
    if card is None:
        return
    now = b.clock.time()
    if card["bonus"] > 0:
        st.paused_seen = bool(card["paused"])
        st.until = 0.0 if card["paused"] else now + max(0, int(card["seconds"]))
    if not in_dungeon(b):
        st.seen_outside = True
        if card["bonus"] <= 0:
            st.until, st.paused_seen = 0.0, False


def _look(b: Bot, st: Cards, fresh: bool) -> dict[str, Any] | None:
    sheet = _sheet(b, fresh=fresh)
    card = card_of(sheet)
    _note(b, st, card)
    if st.script_used is not None and sheet and card is not None and card["bonus"] > 0 \
            and b.clock.time() - sheet.get("age", 999) >= st.script_used + 1:
        st.script_used = None      # read since the script's use (an age is whole seconds): it is seen
    return card


def _have_one(b: Bot, st: Cards, now: float) -> bool:
    """The sheet shows no card, but one is there all the same: one used that the sheet didn't show
    (for its half hour), or, inside a dungeon, the last one seen (paused, or with time left)."""
    if now < st.blind_until or (st.script_used is not None and now < st.script_used + CARD_SECONDS):
        return True
    if not in_dungeon(b):
        return False
    if st.paused_seen or now < st.until:
        _once(b, st, "dungeon blind", _("the character sheet shows no experience card inside the dungeon - "
                                        "keeping the one we have, not using another"))
        return True
    version = int(getattr(b, "agent_version", 0) or 0)
    if version and version < INSIDE_AGENT and not st.seen_outside:
        # this agent's sheet never shows a card inside, and no sheet outside said there is none:
        # a card running (or paused, run again on the way in) would get a second one on top
        _once(b, st, "blind inside", _("this game's agent can't read the experience card inside a dungeon, and "
                                       "none was read before coming in - not using one here (restart the game "
                                       "so the new agent loads)"), speak=True)
        return True
    return False


def on_farm(b: Bot, now: float | None = None) -> None:
    """Between fights on the farm: a paused card runs again, and with kinds ticked (xp_cards) a new
    card of the strongest of them in the bag is used when none runs. Looks every LOOK_EVERY seconds at most."""
    keep, pause = wanted(b.p)
    if not (keep or pause):
        return
    st = state(b)
    now = b.clock.time() if now is None else now
    _came_in(b, st)
    if now < st.next_look or now < st.rest_until or not _usable(b, st):
        return
    st.next_look = now + LOOK_EVERY
    card = _look(b, st, fresh=st.fresh_look)
    st.fresh_look = False
    if card is None:
        _once(b, st, "unknown", _("can't read the experience card from the character sheet yet"))
        return
    if card["bonus"] > 0:
        # (inside a dungeon the game runs a paused card by itself; one still shown paused is run
        # again here too, except where only the end chest gives experience: before_chest does it)
        if card["paused"] and dungeon_kind(b) != CHEST:
            _toggle(b, st, "resume", _("back on the farm"))
        return
    if not keep or _have_one(b, st, now):
        return
    if dungeon_kind(b) == CHEST:
        _once(b, st, "chest %s" % b.map_id(),
              _("in {map}: no experience card used until its end chest - the dungeon's experience comes "
                "with the chest", map=atlas.label(b.map_id())))
        return
    _use(b, st, keep)


def _came_in(b: Bot, st: Cards) -> None:
    """A dungeon entered since the last farm look: look at once, on a new sheet. The waits are
    cleared (the look every LOOK_EVERY, and a rest after "none in the bag" or a failure): with no
    card running, an experience dungeon's card starts at its first look, not up to ten minutes into
    its fifteen."""
    here = b.map_id()
    if here == st.map:
        return
    st.map = here
    if in_dungeon(b):
        st.next_look = st.rest_until = 0.0
        st.fresh_look = True


def before_the_door(b: Bot) -> None:
    """At a dungeon's door: only a look at the card (nothing pressed - the game runs a paused one by
    itself as we go in, and a resume here spent it on the walk in). What it shows is what the
    dungeon's looks go by when the sheet inside can't show the card (an agent before INSIDE_AGENT)."""
    keep, pause = wanted(b.p)
    if not (keep or pause):
        return
    st = state(b)
    if _usable(b, st):
        _look(b, st, fresh=True)


def before_chest(b: Bot) -> None:
    """Just before opening our own end chest of a dungeon that gives its experience with it: with
    kinds ticked and no card running, the strongest ticked one in the bag is used now. A card the
    sheet shows running (paused ones run again in a dungeon by themselves) is left as it is, and a
    sheet that can't be read uses nothing: a second card adds its half hour to one already there.
    One still shown paused (the game didn't run it on the way in) runs again now, with either tick on."""
    keep, pause = wanted(b.p)
    if not (keep or pause) or dungeon_kind(b) != CHEST:
        return
    st = state(b)
    if not _usable(b, st):
        return
    card = _look(b, st, fresh=True)
    if card is None:
        _once(b, st, "unknown", _("can't read the experience card from the character sheet yet"))
        return
    if card["bonus"] > 0:
        if card["paused"]:
            _toggle(b, st, "resume", _("for the experience of the end chest"))
        return
    if not keep or _have_one(b, st, b.clock.time()):
        return
    st.said.discard("none")        # the chest is worth saying it again: no card for its experience
    if _use(b, st, keep):
        b.log(_("for the experience of the end chest"))


def left_dungeon(b: Bot, why: str) -> None:
    """The game has just put us out of a dungeon (its timer, its end chest, a death): a running card
    is paused at once, with xp_card_pause on, instead of at the next trip or the end of the run. A
    move on to the next part of the same dungeon is still inside: nothing then. One try, whatever
    rest an earlier failure left: this is the moment that matters."""
    if not wanted(b.p)[1] or in_dungeon(b):
        return
    st = state(b)
    if not _usable(b, st):
        return
    st.rest_until = 0.0
    _pause_running(b, st, why, fresh_first=True)


def away(b: Bot, why: str) -> None:
    """Leaving the monsters (why: where to): pause a running card, with xp_card_pause on."""
    if not wanted(b.p)[1]:
        return
    st = state(b)
    if b.clock.time() < st.rest_until or not _usable(b, st) or in_dungeon(b):
        return
    _pause_running(b, st, why, fresh_first=False)


def _pause_running(b: Bot, st: Cards, why: str, fresh_first: bool) -> None:
    """Pause the card a fresh sheet shows running, unless it is nearly over. fresh_first: the last
    sheet isn't trusted to say nothing runs (it may come from inside the dungeon just left)."""
    if fresh_first:
        card = card_of(b.refresh_sheet(force=True))   # read now: not even a few seconds old
        _note(b, st, card)
    else:
        card = _look(b, st, fresh=False)
        if card is None or card["bonus"] <= 0 or card["paused"]:
            return                 # nothing running (the sheet after every kill says so)
        card = _look(b, st, fresh=True)
    if card is None or card["bonus"] <= 0 or card["paused"]:
        return
    if card["seconds"] < MIN_LEFT:
        return                     # the pause would cost most of what is left
    _toggle(b, st, "pause", why)
    st.next_look = 0.0             # back on the farm, it runs again at the first look


def _toggle(b: Bot, st: Cards, want: str, why: str) -> bool:
    """Pause or resume, then the sheet read until it shows it. True when it did."""
    if not _sheet(b, fresh=True):
        return False
    reply = b.a.send("xpbonus " + want)
    if reply != "sent":
        st.rest_until = b.clock.time() + REST
        if "already" in reply:
            st.next_look = 0.0     # the sheet changed under us (the player pressed it): look again
            return False
        _once(b, st, "toggle " + reply, _("couldn't {what} the experience card: {why} - trying again in a minute",
                                         what=_("pause") if want == "pause" else _("resume"), why=reply))
        return False
    paused = want == "pause"
    end = b.clock.time() + WAIT
    card: dict[str, Any] | None = None
    while b.clock.time() < end:
        b.sleep(0.4)
        card = card_of(b.refresh_sheet(force=True))
        if card is not None and card["bonus"] > 0 and card["paused"] == paused:
            break
    else:
        st.rest_until = b.clock.time() + REST
        _once(b, st, "unconfirmed " + want, _("the character sheet didn't show the experience card {what} - "
                                              "looking again in a minute",
                                              what=_("paused") if paused else _("running")))
        return False
    assert card is not None
    _note(b, st, card)
    if paused:
        st.paused += 1
        b.log(_("experience card paused ({card}): {why}", card=describe(card), why=why))
    else:
        st.resumed += 1
        b.log(_("experience card running again ({card}): {why}", card=describe(card), why=why))
    return True


def _use(b: Bot, st: Cards, kinds: list[float]) -> bool:
    """A card of the strongest ticked kind in the bag, then the sheet read until it runs. True when
    it does. Ticked kinds only: a stronger card in the bag is never used in their place."""
    from . import restarts         # here: restarts uses the menus, which the Bot is part of
    at = restarts.soon(b)
    if at is not None:
        _once(b, st, "restart %d" % at, _("no experience card started: the server restarts at {time}, which wipes it",
                                          time=restarts.hour(at)))
        st.rest_until = b.clock.time() + REST
        return False
    found = [c for c in cards_in(b.bag_rows()) if round(c[0], 2) in kinds]
    if not found:
        if len(kinds) == 1:
            line = _("no {card} in the bag - farming on without an experience card", card=name_of(kinds[0]))
        else:
            line = _("none of the ticked experience cards in the bag - farming on without one")
        _once(b, st, "none", line, speak=True)
        st.rest_until = b.clock.time() + 10 * REST        # a card looted, bought or traded in comes into use later
        return False
    st.said.discard("none")
    _power, name, count = found[-1]                       # cards_in lists them weakest first
    if not _sheet(b, fresh=True):
        return False
    if not b.use_item(name):
        st.rest_until = b.clock.time() + REST
        return False
    end = b.clock.time() + WAIT
    card: dict[str, Any] | None = None
    while b.clock.time() < end:
        b.sleep(0.4)
        card = card_of(b.refresh_sheet(force=True))
        if card is not None and card["bonus"] > 0:
            break
    else:
        # the game took it all the same (its time adds to any card running): no other for its half hour
        st.used += 1
        st.blind_until = b.clock.time() + CARD_SECONDS
        first = "unused" not in st.said
        st.said.add("unused")
        b.log(_("used a {card}, but the character sheet doesn't show it - no other experience card for "
                "{m} minutes", card=name, m=CARD_SECONDS // 60), speak=first)
        return False
    assert card is not None
    _note(b, st, card)
    st.used += 1
    b.log(_("experience card started: {card} ({left} more in the bag; {now})", card=name, left=count - 1,
            now=describe(card)))
    return True
