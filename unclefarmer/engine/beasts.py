"""Fusion beasts: ride the fastest Swift one while travelling, fight in the best Fierce one.

What the game showed in testing:
  - Using a beast on the fusion beast panel (panel 2, the use key) fuses it; using the active one
    un-fuses. Using another one while fused swaps in one press.
  - Fusing, swapping and un-fusing cost nothing that showed: no per-beast cooldown, no fusion
    power message. BUT the server allows one change per 6.0 to 6.4 s: a use pressed sooner is sent
    and silently ignored (11 ignored presses per toggle in the test). So we wait out that gap and
    press once - never spam the server.
  - Nightmare Beast took us from 4.14 to 5.83 tiles/s (the server sends the new speed, IN op=39) and
    added its max HP; Werewolf added its +6000 max HP.
  - Swift beasts disable every skill (the game's own description), so they must come off before a
    fight. Fierce beasts add attack, defence and HP and keep skills.
  - Fusion power (the T key's answer, "points;fusion"): about 3 a minute goes while fused, about 6 a
    minute comes back while not (two characters, one night). From 100 that is half an hour of
    riding; the game's guide says no fusing under 10, and at 0 the beast comes off by itself.
Kinds, speeds and levels come from data/beasts.json, built from the game's fusion beast texts.

When a beast goes on: only after QUIET seconds with nothing striking us or our pet and our HP not
falling (Bot.last_attacked, kept by Bot.attackers and look_after). A change asked for in combat is
ignored by the server and costs the presses' waits. Getting OFF a Swift beast for a fight is not
held back: its skills are off. When the game doesn't take a beast, it is left alone for a while that
grows with each refusal in a row (REFUSED_FOR, doubled up to REFUSED_MAX), the run goes on, and the
refusal is logged once until the beast is taken again.

Farming inside a danger zone (engine/zonefarm), the beast that protects there is left as it is by
ensure() and off() (the bot's `zone` state says when), and while its fusion power refills, or is
kept for a zone, no beast that costs power goes on. The zone farming puts its beast on with wear()
and takes it off with take_off(). The same for a map poisoned all over (engine/poisonmap); on one,
without its talent, ensure() and off() never swap nor take off the beast that is on.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TYPE_CHECKING

from .. import datafile, jsonio as json
from ..clock import CLOCK, Clock, clock_for
from ..i18n import _
from .botparts.base import in_secret_room

if TYPE_CHECKING:
    from .bot import Bot

FIGHT, TRAVEL = "fight", "travel"
GAP = 6.4          # seconds the server wants between two fusion changes. Measured 2026-12-20, by
                   # hand with a Swift beast: off after on taken at 6.0 s and refused at 5.0; on
                   # after off taken at 6.4 s and refused at 6.0. A refused press does not push the
                   # delay back: refused at 3 or 5 s, then taken from 6.5 s.
TRIES = 5          # presses before a change counts as refused, PRESS_WATCH apart: a refused press
                   # doesn't push the server's delay back (measured 2026-12-20: pressed every 2 s
                   # after a change, taken at 6.0 s; every second, at 7.0 s)
PRESS_WATCH = 2.0  # seconds each press is given to show, which is also the time to the next one
AFTER_FIGHT = 8    # no mounting this soon after combat: the server lets no Swift beast on while you
                   # are in combat. Measured 2026-12-20: taken 16, 12, 8 and 6 s after the last hit
                   # received (one try each, the monster killed), lower not tried; 8 keeps a margin.
                   # Seen 2026-10-04 and not explained: 3 presses ignored in the 20 s after a fight.
REFUSED_FOR = 10   # a beast the game wouldn't take is tried again after this long, not never
WALK_REFUSED_FOR = 10   # the walking assistant's first wait: riding is all it does
REFUSED_MAX = 600  # each refusal in a row doubles the wait, up to this (WALK_REFUSED_MAX walking)
WALK_REFUSED_MAX = 60
QUIET = 6.0        # seconds with no attack on us or our pet before a beast is put on
AFTER_DEATH = 6.5  # seconds after a death before a beast is put on: the server still counts us in
                   # combat and refuses it without a word, and the press after that waits out GAP
                   # (live 2026-11-16, XP loser: pressed 4 s after the death and refused, the beast
                   # came 10 s after the respawn; pressed 6 s after it, on at once)
RIDE_CHECK = 4.0   # seconds between "still on the Swift beast?" checks while walking
FRESH = 3.0        # a reading of the panel older than this is made again before HP or MP go by it
MIN_POWER = 15     # fusion power under which only "costs no fusion power" beasts are used
REFILL_POWER = 50  # ... and up to which it comes back before one is put on again. Measured
                   # 2026-11-18: a beast on costs 3 a minute, moving or not; off, it comes back at
                   # 6 a minute. Put back on at MIN_POWER, it was off again within two minutes: a
                   # change every 2.5 minutes. From 50 it rides about 13 minutes, rests about 7.
RIDE_MIN = 30      # steps: a walk shorter than this is not worth putting a beast on for (b.walk_left)
POWER_EVERY = 20.0 # while riding, read fusion power with the T key this often (it costs nothing)
POISON_MOUNT_WAIT = 30.0    # seconds to wait for a beast to go on at a poisoned map's door (travel)
_known: dict[str, dict[str, Any]] | None = None


def known() -> dict[str, dict[str, Any]]:
    """{beast kind: what the game texts say about it (kind, speed, free...)}, from data/beasts.json."""
    global _known
    if _known is None:
        got: dict[str, Any] = datafile.read_or("beasts.json", dict, {})
        found: object = got.get("beasts")
        _known = found if json.is_object(found) else {}
    return _known


def owned(b: Bot) -> list[dict[str, Any]]:
    """The character's beasts in panel order, each with what the game texts say about its kind."""
    return listed(b) or []


def listed(b: Bot) -> list[dict[str, Any]] | None:
    """owned(), but None when the panel can't be read (the game answers with an error): no beasts and
    no answer are not the same."""
    rows = b.a.json("mem beasts")
    if not json.is_array(rows):
        return None
    described(rows)
    if rows:       # (every mount, dismount and walk reads the panel: HP and MP go by this)
        _note_beast_on(b, next((r for r in rows if r.get("active")), None))
    return rows


def described(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The panel's rows (`mem beasts`), each with what the game texts say about its kind."""
    info = known()
    for r in rows:
        about: dict[str, Any] = info.get(r["name"], {})
        r.update({k: v for k, v in about.items() if k != "text"})
        r.setdefault("kind", "unknown")
    return rows


def carries(rows: list[dict[str, Any]], refused: Mapping[int, float], clock: Clock = CLOCK) -> bool:
    """One of these beasts is on, or could be put on (ride_any's own kinds, for poisoned ground)
    before the wait at its door is over: a refusal or a cooldown that ends by then is no reason to go
    round."""
    if any(r.get("active") for r in rows):
        return True
    return any(r["kind"] in ("swift", "fierce") and usable(r, refused, clock, POISON_MOUNT_WAIT) for r in rows)


def _note_beast_on(b: Bot, active: dict[str, Any] | None) -> None:
    """Keep what the panel shows is on, and when that was last seen to change."""
    now = clock_for(b).time()
    seen: tuple[dict[str, Any] | None, float] | None = getattr(b, "beast_seen", None)
    if seen is not None and (seen[0] or {}).get("id") != (active or {}).get("id"):
        b.beast_changed_at = now
    b.beast_seen = (active, now)


def swift_ridden(b: Bot) -> dict[str, Any] | None:
    """The Swift beast we ride, or None. Goes by the panel as last read; one that said so more than
    FRESH seconds ago is read again first, as a beast also comes off without us (a death, no fusion
    power left, by hand)."""
    seen: tuple[dict[str, Any] | None, float] | None = getattr(b, "beast_seen", None)
    if seen is None or seen[0] is None or seen[0].get("kind") != "swift":
        return None
    if clock_for(b).time() - seen[1] <= FRESH:
        return seen[0]
    if not owned(b):
        return None          # it can't be read: taken as on foot, so that potions aren't held back
    active = b.beast_seen[0] if b.beast_seen else None
    return active if active is not None and active.get("kind") == "swift" else None


def speed_bonus(b: Bot) -> tuple[int, int] | None:
    """(HP, MP) the Swift beast we ride adds to our maximums, as the game's texts say (0 for one they
    don't describe): what a potion would fill for nothing, as it goes when we get off. None on no Swift
    beast, and where its bonus protects us (a danger zone, a poisoned map)."""
    active = swift_ridden(b)
    if active is None:
        return None
    zone = getattr(b, "zone", None)     # (asked only on a Swift one: the poison's check reads the game)
    if zone is not None and (zone.holds_beast() or zone.keeps_beast_on(b)):
        return None
    return int(active.get("hp") or 0), int(active.get("mp") or 0)


def owned_again(b: Bot) -> list[dict[str, Any]]:
    """owned(), asked once more a moment later when the list comes back empty (a busy game)."""
    rows = owned(b)
    if not rows:
        b.sleep(0.3)
        rows = owned(b)
    return rows


def usable(r: dict[str, Any], refused: Mapping[int, float], clock: Clock = CLOCK, within: float = 0.0) -> bool:
    """Can be put on now; within: or will be that many seconds from now."""
    now = clock.time() * 1000
    soon = clock.time() + within
    return (refused.get(r["id"], 0) < soon
            and not (r.get("usable_at") and r["usable_at"] > soon * 1000)
            and not (r.get("expires_at") and r["expires_at"] < now))


def choose(rows: list[dict[str, Any]], purpose: str, refused: Mapping[int, float] | None = None,
           clock: Clock = CLOCK) -> dict[str, Any] | None:
    """The beast that fits: fastest Swift for travel; strongest Fierce for a fight (by level, then
    HP). None when nothing fits - then travel goes on foot and a fight goes without a beast."""
    refused = refused or {}
    if purpose == TRAVEL:
        pool = [r for r in rows if r["kind"] == "swift" and usable(r, refused, clock)]
        return max(pool, key=lambda r: (r.get("speed", 0), r.get("free", False)), default=None)
    pool = [r for r in rows if r["kind"] == "fierce" and usable(r, refused, clock)]
    return max(pool, key=lambda r: (r.get("level", 0), r.get("hp", 0)), default=None)


def power(me: dict[str, Any]) -> int | None:
    """Fusion power now, or None when no recent reading: the T key's answer (agent v24) if under a
    minute old, else the character sheet if under five."""
    pts: dict[str, Any] = me.get("points") or {}
    if pts.get("fusion", -1) >= 0 and pts.get("age_ms", 1e9) < 60000:
        return pts["fusion"]
    sheet: dict[str, Any] = me.get("sheet") or {}
    if sheet.get("fusion", -1) >= 0 and sheet.get("age", 999) < 300:
        return sheet["fusion"]
    return None


def attacked_since(b: Bot) -> float:
    """Seconds since something last struck us or our pet, or our HP fell (Bot.last_attacked).
    attackers() is asked first: it notes the newest strike as it reads the casts."""
    look = getattr(b, "attackers", None)
    if look is not None:
        look()
    return clock_for(b).time() - getattr(b, "last_attacked", 0.0)


def _too_soon(b: Bot) -> bool:
    """Attacked within QUIET seconds: no beast goes on now. Said once until it has been quiet."""
    since = attacked_since(b)
    if since >= QUIET:
        b.said_beast_waits = False
        return False
    if not getattr(b, "said_beast_waits", False):
        b.said_beast_waits = True
        b.log(_("attacked {secs} s ago - the fusion beast waits until {quiet} s without an attack",
                secs=round(max(since, 0.0), 1), quiet=int(QUIET)))
    return True


def _refused(b: Bot, beast: dict[str, Any]) -> None:
    """The game didn't take beast: leave it alone for a while that grows with each refusal in a
    row, and say so the first time only."""
    walking = getattr(b, "walk_only", False)
    counts: dict[int, int] = b.__dict__.setdefault("beast_refusals", {})
    n = counts[beast["id"]] = counts.get(beast["id"], 0) + 1
    base, top = (WALK_REFUSED_FOR, WALK_REFUSED_MAX) if walking else (REFUSED_FOR, REFUSED_MAX)
    wait = min(top, base * 2 ** (n - 1))
    b.beasts_refused[beast["id"]] = clock_for(b).time() + wait
    if n == 1:
        b.log(_("the game wouldn't take {beast} now; trying again later", beast=beast["name"]))


def _taken(b: Bot, beast: dict[str, Any]) -> None:
    counts: dict[int, int] = b.__dict__.setdefault("beast_refusals", {})
    n = counts.pop(beast["id"], 0)
    if n > 1:
        b.log(_("{beast} taken after {n} refusals", beast=beast["name"], n=n))


def ensure(b: Bot, purpose: Any = None) -> None:
    """Get into the right beast for purpose (or out of a Swift one before a fight). Quiet and
    cheap when it is already right; never stops the run if the panel can't be worked. A beast goes
    on only after QUIET seconds without an attack. Never while a danger zone needs the beast as it
    is."""
    zone = getattr(b, "zone", None)
    if zone is not None and zone.holds_beast():
        return
    rows = owned(b)
    if purpose == TRAVEL and _travel_waits(b, rows):
        return
    if not rows:
        return
    if zone is not None and any(r["active"] for r in rows) and zone.keeps_beast_on(b):
        return       # on a poisoned map, it is what keeps us alive: never swapped there
    pick = _setting(b, purpose)
    want, low_power = _wanted(b, rows, purpose, pick)
    kept = want is not None and not want.get("free") and zone is not None and zone.blocks_beast()
    if kept:
        want = _free_instead(b, rows, purpose, pick)     # its fusion power is kept for a danger zone
    active = next((r for r in rows if r["active"]), None)
    if want is None:
        if kept:
            if purpose == TRAVEL:
                _on_foot(b, "zone", _("on foot: the fusion power is kept for the danger zone"))
        elif purpose == TRAVEL and not (low_power and pick != "none"):
            _say_why_no_mount(b, rows, pick)
        _off_the_swift_one(b, rows, active, purpose)
        return
    if active and active["id"] == want["id"]:
        return
    if purpose == TRAVEL and _short_walk(b):
        return            # whatever is on stays on: no change for a few steps
    _put_on(b, rows, want, active, purpose)


def _setting(b: Bot, purpose: Any) -> str:
    """The player's beast for this purpose: "none", "auto" or a name."""
    pick = b.p.get("speed_beast" if purpose == TRAVEL else "fight_beast", "auto" if purpose == TRAVEL else "none")
    if pick == "none" and purpose == TRAVEL and getattr(b, "walk_only", False):
        return "auto"     # the walking assistant always rides: that is what it is for
    return pick


def _wanted(b: Bot, rows: list[dict[str, Any]], purpose: Any, pick: str) -> tuple[dict[str, Any] | None, bool]:
    """(the beast that should be on for purpose, None for none; fusion power low)."""
    refused = b.beasts_refused
    pw = power(b.me())
    low_power = _resting(b, pw)
    if pick == "none":
        want = None       # the player's choice (for fighting: only get off the Swift one)
    elif pick == "auto":
        want = choose(rows, purpose, refused, clock_for(b))
    else:                 # one beast by name, while it is usable
        want = next((r for r in rows if r["name"] == pick and usable(r, refused, clock_for(b))), None)
    if want is not None and low_power and not want.get("free"):
        # The game's guide: transforming uses fusion power, below 10 you can't transform, at 0 it
        # ends, and it recovers while not transformed. Let it recover instead of riding.
        if not getattr(b, "said_low_power", False):
            b.said_low_power = True
            b.log(_("fusion power {n} - on foot until it is back to {back}", n=int(pw or 0), back=REFILL_POWER))
        want = None
    elif not low_power:
        b.said_low_power = False
    return want, low_power


def _off_the_swift_one(b: Bot, rows: list[dict[str, Any]], active: dict[str, Any] | None, purpose: Any) -> None:
    """Nothing fits. A Swift beast must not stay on for a fight: its skills are off."""
    if purpose == FIGHT and active and active["kind"] == "swift" and _press(b, rows, active):
        b.log(_("got off {beast} for the fight", beast=active["name"]))


def _free_instead(b: Bot, rows: list[dict[str, Any]], purpose: Any, pick: str) -> dict[str, Any] | None:
    """What goes on instead of a beast whose fusion power is kept: with "auto" for travel, a Swift
    one that costs none."""
    if purpose != TRAVEL or pick != "auto":
        return None
    return choose([r for r in rows if r.get("free")], TRAVEL, b.beasts_refused, clock_for(b))


def _short_walk(b: Bot) -> bool:
    """The walk ahead on this map is known, and too short to be worth a beast: putting one on just
    after a door or for the last few steps costs fusion power and saves nothing."""
    left = getattr(b, "walk_left", None)
    return left is not None and left < RIDE_MIN


def _resting(b: Bot, pw: int | None) -> bool:
    """Is fusion power coming back? From under MIN_POWER until REFILL_POWER, not just over
    MIN_POWER again (b.power_resting). Without a reading, as it was."""
    if pw is not None and pw < MIN_POWER:
        b.power_resting = True
    elif pw is not None and pw >= REFILL_POWER:
        b.power_resting = False
    return pw is not None and getattr(b, "power_resting", False)


def _travel_waits(b: Bot, rows: list[dict[str, Any]]) -> bool:
    """True when travel must stay on foot before any beast is looked at: the panel unread, the
    server still counting the last fight as combat (walks check again), monsters on us."""
    if not rows:
        _on_foot(b, "panel", _("on foot: the fusion beast list couldn't be read"))
        return True
    since = clock_for(b).time() - getattr(b, "last_combat", 0)
    if since < AFTER_FIGHT:
        _on_foot(b, "fight", _("on foot for {secs} s more: the server still counts the last fight as combat",
                               secs=int(AFTER_FIGHT - since + 0.99)))
        return True
    return _on_foot_for_a_fight(b)


def _on_foot(b: Bot, reason: str, line: str) -> None:
    """Travel stays on foot for `reason`: logged once per reason in a run, so a slow trip says
    why without a line at every leg."""
    said: set[str] = b.__dict__.setdefault("on_foot_said", set())
    if reason not in said:
        said.add(reason)
        b.log(line)


def _say_why_no_mount(b: Bot, rows: list[dict[str, Any]], pick: str) -> None:
    """No beast fits for travel: say which rule kept us on foot (see _on_foot)."""
    if pick == "none":
        _on_foot(b, "setting", _("on foot: the travel fusion beast is set to none in the character settings"))
        return
    clock = clock_for(b)
    swift = [r for r in rows if r["kind"] == "swift" and (pick == "auto" or r["name"] == pick)]
    if not swift:
        strange = [r["name"] for r in rows if r["kind"] == "unknown" and (pick == "auto" or r["name"] == pick)]
        if strange:
            # a beast newer than data/beasts.json: the bot can't tell a Swift one from the rest
            _on_foot(b, "unknown", _("on foot: {beasts} isn't in the bot's list of fusion beasts yet, so it "
                                     "can't tell whether it is a Swift one - please report its description",
                                     beasts=", ".join(strange)))
            return
        _on_foot(b, "none", _("on foot: no Swift fusion beast to ride") if pick == "auto"
                 else _("on foot: {beast} isn't among our fusion beasts", beast=pick))
        return
    now_ms = clock.time() * 1000
    waits = [r for r in swift if r.get("usable_at") and r["usable_at"] > now_ms]
    if waits:
        r = min(waits, key=lambda r: r["usable_at"])
        _on_foot(b, "cooldown", _("on foot: the game won't let {beast} on for {secs} s more",
                                  beast=r["name"], secs=int((r["usable_at"] - now_ms) / 1000 + 0.99)))
    elif all(r.get("expires_at") and r["expires_at"] < now_ms for r in swift):
        _on_foot(b, "expired", _("on foot: our Swift fusion beast has expired"))
    # otherwise refused a moment ago: _refused already said so


def _bare_in_a_zone(b: Bot, rows: list[dict[str, Any]]) -> bool:
    """In a danger zone with no beast on: walking out comes first. The presses take several seconds in
    which nothing else is looked at."""
    if any(r["active"] for r in rows) or getattr(b, "zone", None) is None or not hasattr(b, "map_id"):
        return False
    from . import hazards        # (which imports this module's users)
    return hazards.standing_in(b)


def _put_on(b: Bot, rows: list[dict[str, Any]], want: dict[str, Any], active: dict[str, Any] | None,
            purpose: Any) -> None:
    """Fuse with want, once QUIET seconds have passed without an attack (see the notes). When it
    doesn't go on before a fight, a Swift beast still comes off: its skills are off."""
    if _bare_in_a_zone(b, rows):
        return
    if not _too_soon(b):          # (in combat the server ignores the change)
        _after_death(b)
        if _press(b, rows, want, until_attacked=True):
            _taken(b, want)
            b.log(_("riding {beast}", beast=want["name"]) if purpose == TRAVEL
                  else _("fighting as {beast}", beast=want["name"]))
            return
        if _bare_in_a_zone(b, owned(b)):
            return                # given up to walk out: not a refusal
        if attacked_since(b) < QUIET:
            _too_soon(b)          # an attack came while pressing: not a refusal, just not now
        else:
            _refused(b, want)     # level, combat the agent didn't see...: try again later
        if purpose == FIGHT:
            rows = owned(b)       # (looked at again: a press may have been taken late)
            active = next((r for r in rows if r["active"]), None)
    _off_the_swift_one(b, rows, active, purpose)


def _after_death(b: Bot) -> None:
    """Just after a death the server refuses a fusion beast, and a refused press costs the wait
    before the next one (GAP): wait until AFTER_DEATH seconds have passed since the death instead,
    said once a run."""
    left = getattr(b, "last_death", 0.0) + AFTER_DEATH - clock_for(b).time()
    if not 0 < left <= AFTER_DEATH:
        return
    if not getattr(b, "said_after_death", False):
        b.said_after_death = True
        b.log(_("the fusion beast waits {secs} s: the game refuses one this soon after a death",
                secs=round(left, 1)))
    b.sleep(left)


def _on_foot_for_a_fight(b: Bot) -> bool:
    """Monsters on us (something cast at us or our pet lately, Bot.attackers): the fight comes
    first, on foot - the game refuses a mount in combat, and a Swift beast can't use skills. Said
    once while it lasts. True: no mounting now."""
    look = getattr(b, "attackers", None)      # (a stand-in bot without cast reports: never)
    if not (look is not None and look()):
        b.said_no_mount = False
        return False
    if not getattr(b, "said_no_mount", False):
        b.said_no_mount = True
        b.log(_("attacked - staying on foot, no fusion beast until the fight is over"))
    return True


def keep_riding(b: Bot, read_power: bool = True) -> None:
    """While travelling: back onto the Swift beast if we came off it, the game refused it a moment
    ago, or a fight just before the walk kept it off (AFTER_FIGHT: a dungeon that puts us out
    seconds after the last kill), checked every few seconds so it costs almost nothing. The walking
    assistant (read_power) reads fusion power with the T key every POWER_EVERY while it can matter
    (_power_matters), so once it runs
    out, ensure() waits on foot until it has come back to REFILL_POWER instead of asking the game
    every few seconds; other travel leaves the T key alone (what it does differs by class)."""
    now = clock_for(b).time()
    if now - getattr(b, "last_ride_check", 0) < RIDE_CHECK:
        return
    b.last_ride_check = now
    if in_secret_room(b):
        return       # no beast goes on in there: it would spend its fusion, and turn harvesting off
    key = b.p.get("points_key")
    if read_power and key and now - getattr(b, "last_points_key", 0) >= POWER_EVERY:
        b.last_points_key = now
        if _power_matters(owned(b)):
            b.key(key, 30)
            b.sleep(0.4)      # the answer is a round trip away
    ensure(b, TRAVEL)


def _power_matters(rows: list[dict[str, Any]]) -> bool:
    """Can a fusion power reading change anything on a walk: a Swift beast that costs power is ours
    to ride, or a beast that costs it is on (or the list couldn't be read)."""
    return not rows or any(not r.get("free") and (r["kind"] == "swift" or r["active"]) for r in rows)


def ride_any(b: Bot) -> bool:
    """On a fusion beast, any kind, for poisoned ground (Polson Wetland): a fused character takes
    no poison damage there. The fastest Swift one, else the strongest Fierce one; the travel-beast
    setting doesn't matter here, the poison does. True once one is on (or already was)."""
    rows = owned(b)
    active = next((r for r in rows if r["active"]), None)
    if active is not None:
        return True
    if not rows or clock_for(b).time() - getattr(b, "last_combat", 0) < AFTER_FIGHT:
        return False      # nothing to ride, or the server still counts the last fight as combat
    clock = clock_for(b)
    want = choose(rows, TRAVEL, b.beasts_refused, clock) or choose(rows, FIGHT, b.beasts_refused, clock)
    if want is None:
        return False
    _put_on(b, rows, want, None, TRAVEL)
    return any(r["active"] for r in owned(b))


def off(b: Bot) -> None:
    """Get off whatever beast is on (the end of a run, somewhere safe), unless a danger zone or a
    poisoned map needs it."""
    zone = getattr(b, "zone", None)
    if zone is not None and (zone.holds_beast() or zone.keeps_beast_on(b)):
        return
    take_off(b)


def take_off(b: Bot) -> bool:
    """Get off the beast that is on. True once it is off."""
    rows = owned(b)
    active = next((r for r in rows if r["active"]), None)
    if active and _press(b, rows, active):
        b.log(_("got off {beast}", beast=active["name"]))
        return True
    return False


def wear(b: Bot, beast_id: int) -> bool:
    """Fuse with this beast to go into a danger zone (outside it): as any beast, only after QUIET
    seconds without an attack. True once it is on."""
    rows = owned_again(b)
    want = next((r for r in rows if r["id"] == beast_id), None)
    if want is None:
        return False
    if not want["active"]:
        _put_on(b, rows, want, next((r for r in rows if r["active"]), None), FIGHT)
    return any(r["id"] == beast_id and r["active"] for r in owned_again(b))


def _wait_the_gap(b: Bot, until_attacked: bool) -> bool | None:
    """Wait out the server's delay since the last change. None: attacked while about to put a beast on
    (until_attacked), give up. True: potions and a death were seen to meanwhile."""
    wait = getattr(b, "last_beast_change", 0) + GAP - clock_for(b).time()
    looked = False
    while wait > 0:                # counted down by what was slept: never longer than the gap
        step = min(wait, 0.5)
        b.sleep(step)
        wait -= step
        if attacked_since(b) >= QUIET:
            continue
        if until_attacked:
            return None
        look = getattr(b, "look_after", None)     # (a stand-in bot without it: only waits)
        if look is not None:
            look()
            looked = True
            wait = min(wait, getattr(b, "last_beast_change", 0) + GAP - clock_for(b).time())
    return looked


def _press(b: Bot, rows: list[dict[str, Any]], beast: dict[str, Any], until_attacked: bool = False) -> bool:
    """Put the fusion beast panel's cursor on beast and press the use key. True once the game
    shows the change (the beast became active, or stopped being active). until_attacked: give up
    as soon as something attacks us (putting a beast on), so the fight is never kept waiting.
    A press that changes nothing is made again every PRESS_WATCH, TRIES in all.
    Getting one off under attack, potions and a death are seen to while we wait (look_after)."""
    index = next(i for i, r in enumerate(rows) if r["id"] == beast["id"])
    was = beast["active"]
    clear = getattr(b, "clear_popups", None)      # a window left open (the character sheet...) takes
    if clear is not None:                         # the panel's keys, and every press would be lost
        clear(force=True)
    for attempt in range(TRIES):
        looked = _wait_the_gap(b, until_attacked)
        if looked is None:
            return False
        if until_attacked and attacked_since(b) < QUIET:
            return False
        if attempt and not until_attacked and attacked_since(b) < QUIET:
            look = getattr(b, "look_after", None)
            if look is not None:
                look()                 # potions and a death, between presses too
        if looked or attempt:             # it may have changed meanwhile (a death, a late answer): a press
                                       # would undo that
            now = next((r for r in owned(b) if r["id"] == beast["id"]), None)
            if now and now["active"] != was:
                return True
        if until_attacked and _bare_in_a_zone(b, rows):
            return False
        if not b.panel_cursor(2, index, len(rows)):
            return False
        b.key(b.p["use_key"])
        for _i in range(round(PRESS_WATCH / 0.2)):
            b.sleep(0.2)
            now = next((r for r in owned(b) if r["id"] == beast["id"]), None)
            if now and now["active"] != was:
                b.last_beast_change = clock_for(b).time()
                return True
            if until_attacked and _bare_in_a_zone(b, rows):
                return False
        # Not taken: most likely a change made just before we started (by us or by hand). The server's
        # delay counts from that change, not from this press: press again at once.
    return False
