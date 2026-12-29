"""Farming inside the danger zones (dangerzones.ZONES), when the character's settings say so
(hazard_farm) and it is protected: the Poison Immunity talent for the swamp, or the character's
"fight as fusion beast" as a usable Fierce beast for all three zones.

The visit of a zone, kept in hazards.ZoneState, run by the farm loop (tick) and watched by every
look_after (watch):

  OUT       farming outside; a monster to farm in the zone asks for a visit
  WANT      still outside: no beast that costs fusion power goes on until the power is back to the
            line; then, once it is quiet, the beast goes on and is checked: the game shows it, the
            power, HP at 95 % (red potions; without one, as full as before it went on). A wait that
            isn't for the power (nothing to farm there, no quiet moment, too little HP) gives the
            visit up for now instead (OUT), the beast free again
  IN        the zone is open: walks, targets and patrols go in. The power, the beast or the talent are
            read every few seconds; a reason to leave (due) ends the visit
  LEAVING   walking out with the beast on (engine/hazards)
  RECHARGE  after low power: outside, the beast off, until the power is back to the line

The guard (engine/hazards) and beasts.ensure and off read the visit; this module starts one, and
so does Walk to for a cell in a zone (engine/zonewalk: watched the same way here, the HP and idle
rules apart; its beast, the travel one, stays on at the end).
The talent needs no beast and no power: in once HP is up and it has been quiet.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

import numpy as np

from .. import atlas, dangerzones, jsonio, stats
from ..clock import Clock, clock_for
from ..i18n import N_, _
from . import beasts, bosses, combos, hazards, picking
from .botparts.base import AGENT_SHEET, STOPPING, NoWay, note_failure, skill_things, snap_map
from .hazards import IN, LEAVING, OUT, RECHARGE, WANT, ZoneState

if TYPE_CHECKING:
    from .bot import Bot

READ_EVERY = 5.0          # seconds between two readings of the power, the beast and the talent
SHEET_FRESH = 12.0        # a sheet (or points key) reading older than this is no reading
STALE = 15.0              # inside with no reading for this long: leave
PREY_EVERY = 2.0          # seconds between two looks for a monster to farm in the zone
REASON_FRESH = 10.0       # a monster seen in the zone this recently still asks for a visit
EXPIRY_ENTRY = 180.0      # a beast that expires goes into a zone only with more than this left...
EXPIRY_LEAVE = 120.0      # ...and inside, under this, we walk out
IDLE_LEAVE = 45.0         # inside with no monster in the zone for this long: leave
LOW_HP = 0.60             # under this share of HP inside, with a beast: leave (less time exposed)
ENTER_HP = 0.95           # the share of HP to go in with
ENTER_QUIET = 20.0        # seconds with no HP lost and nothing striking before going in
CALM_WAIT = 90.0          # ready but for the quiet: no new monster is taken on for this long at most...
CALM_AGAIN = 120.0        # ...and not again sooner than this
FILL_WAIT = 30.0          # seconds red potions get to bring HP up once the beast is on
ENTRY_KEEP = 60.0         # the beast on, then attacked: checked again without the full power
ENTER_OVER_EXIT = 5.0     # power over the leave line to go in
POWER_TOL = 0.5           # "back to the line": the sheet says 99.8 when full
ENTER_MARGIN = 5          # cells from the zone and its margin to wait and go in from: the monsters in it let go
ENTER_BLOCK = 60.0        # the beast wouldn't go on: not tried again for this long, doubled each time...
ENTER_BLOCK_MOST = 600.0  # ...up to this
RECHARGE_READ = 30.0      # seconds between two readings of the power while it refills
ADOPT_EVERY = 5.0         # found inside, protected or not: looked at this often at most
TAKE_OFF_AGAIN = 10.0     # a beast the game didn't take off: tried again after this long
OFF_WAIT = 15.0           # attacks keep a beast that is to refill on this long at most, then it comes off
REACH_STEPS = 150         # steps a monster in the zone may be, with it open (walk_dist's limit)
SAY_WAIT_EVERY = 600.0    # "waiting for the power" in the log this often
EXIT_LEAST, EXIT_MOST = 6, 90       # the leave line's bounds...
BACK_LEAST, BACK_MOST = 20, 100     # ...the go back line's...
LINES_APART = 10                    # ...and how far above the first it is at least

_URGENT = ("beast", "talent")      # reasons to leave that no fight waits for
_BEAST_REASONS = ("power", "unread", "beast", "expiring", "hp", "idle")     # ... moot once the talent protects
DUE_LINES = {
    "power": N_("fusion power {n}: leaving {zone}"),
    "unread": N_("fusion power can't be read: leaving {zone}"),
    "beast": N_("{beast} is off: leaving {zone}"),
    "expiring": N_("{beast} expires soon: leaving {zone}"),
    "talent": N_("{what} can't be confirmed: leaving {zone}"),
    "hp": N_("HP is low: leaving {zone}"),
    "idle": N_("no monster left in {zone}: leaving it"),
    "off": N_("farming inside zones is off: leaving {zone}"),
}


# ------------------------------------------------------------------ what is read

def enabled(bot: Bot) -> bool:
    """The character's settings say to farm inside zones."""
    return bool(bot.p.get("hazard_farm", False))


def own_lines(p: dict[str, Any]) -> tuple[float, float]:
    """(leave at, go back at) as a profile gives them, each in its own bounds (leave 6..90, go back
    20..100; no number: the default). The character's window shows them so, and says when it raises
    the go back line."""
    leave = min(EXIT_MOST, max(EXIT_LEAST, _number(p.get("hazard_exit_power", 10), 10.0)))
    back = min(BACK_MOST, max(BACK_LEAST, _number(p.get("hazard_back_power", 100), 100.0)))
    return leave, back


def lines(bot: Bot) -> tuple[float, float]:
    """(leave at, go back at) fusion power, from the character's settings, kept in their bounds: leave
    6..90, go back 20..100 and at least 10 over the leave line."""
    leave, back = own_lines(bot.p)
    return leave, max(back, leave + LINES_APART)


def _number(value: object, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return default
    return float(value)


def fresh_power(bot: Bot, me: dict[str, Any] | None = None) -> float | None:
    """Fusion power from a reading under SHEET_FRESH seconds old (the sheet, else the points key's
    answer), or None. beasts.power takes one minutes old, too old to leave a zone on."""
    me = bot.me() if me is None else me
    sheet: dict[str, Any] = me.get("sheet") or {}
    if sheet.get("fusion", -1) >= 0 and sheet.get("age", math.inf) <= SHEET_FRESH:
        return float(sheet["fusion"])
    points: dict[str, Any] = me.get("points") or {}
    if points.get("fusion", -1) >= 0 and points.get("age_ms", math.inf) <= 1000 * SHEET_FRESH:
        return float(points["fusion"])
    return None


def talent_active(bot: Bot, zone: dangerzones.Zone | dangerzones.PoisonedMap) -> bool | None:
    """The zone's talent is activated; None when the talents can't be read."""
    if zone.talent is None:
        return False
    try:
        sk = bot.a.json("mem skills")
    except STOPPING:
        raise
    except Exception as e:
        note_failure(bot, "reading the talents", e)
        return None
    if not jsonio.is_object(sk) or "error" in sk:
        return None
    return zone.talent in combos.active_talents(sk)


def zone_beast(bot: Bot, rows: list[dict[str, Any]], last: float = 0.0) -> tuple[dict[str, Any] | None, str]:
    """The beast to go in with: the "fight as fusion beast" setting, a Fierce one of ours, not expired
    (nor expiring within `last` seconds), and one that can be put on now.
    "auto" passes over one the game refused lately while another would do. (beast, "") or (None, why):
    "swift:<name>" for a beast whose skills are off in a fight, "unknown:<name>" for one the bot's list
    doesn't have (it can't tell), "expiring:<name>",
    "cooldown" for one the game won't let on just yet (it is waited for), else "none"."""
    pick = str(bot.p.get("fight_beast", "none") or "none")
    if pick == "none":
        return None, "none"
    pool = [r for r in rows if pick == "auto" or r.get("name") == pick]
    if pick != "auto" and pool and pool[0].get("kind") in ("swift", "unknown"):
        return None, "%s:%s" % (pool[0]["kind"], pick)
    clock = clock_for(bot)
    fierce = [r for r in pool if r.get("kind") == "fierce" and lasts(r, clock, 0.0)]
    if not fierce:
        return None, "none"
    lasting = [r for r in fierce if lasts(r, clock, last)]
    if not lasting:
        return None, "expiring:%s" % max(fierce, key=_strength)["name"]
    ready = [r for r in lasting if r.get("active") or beasts.usable(r, {}, clock)]
    if not ready:
        return None, "cooldown"
    # refusals in a row, forgotten once it is taken (Bot.beast_refusals): a time-based one would have
    # run out again by the next try, and the same beast be refused for ever
    refusals: dict[int, int] = getattr(bot, "beast_refusals", {})
    return max(ready, key=lambda r: (0 if r.get("active") else -refusals.get(r["id"], 0), *_strength(r))), ""


def _strength(r: dict[str, Any]) -> tuple[int, int]:
    return r.get("level", 0), r.get("hp", 0)


def lasts(r: dict[str, Any], clock: Clock, seconds: float) -> bool:
    """A beast that expires (expires_at, in ms; 0: never) has more than `seconds` left."""
    until = r.get("expires_at") or 0
    return not until or until / 1000.0 - clock.time() > seconds


def _rows(bot: Bot) -> list[dict[str, Any]]:
    """Our fusion beasts. An empty list is asked for once more when the settings name one, or Walk to
    is inside on one: one unreadable list must not speak a refusal, nor walk us out."""
    st = hazards.state_of(bot)
    if str(bot.p.get("fight_beast", "none") or "none") == "none" and not (st is not None and st.walking):
        return beasts.owned(bot)
    return beasts.owned_again(bot)


def _zone(mid: int) -> dangerzones.Zone | None:
    """The danger zone of a map that can be farmed inside: one the map model closed and knows."""
    zones = dangerzones.for_map(mid)
    if not zones:
        return None
    m = atlas.model(mid)
    if not m.has_zones or m.zone_cut:
        return None
    return next((z for z in zones if z.name not in m.zone_stale), None)


# ------------------------------------------------------------------ a farm's visit

def start(bot: Bot, mid: int, loop: list[tuple[int, int]] | None) -> None:
    """A farm of mid sets out (hazards.around_farm), with its ready patrol loop as drawn. What was
    said stays with the run."""
    st = hazards.state_of(bot)
    if st is None:
        return
    st.end_visit()
    st.looked, st.reason_at, st.prey_at, st.prey = False, -math.inf, -math.inf, False
    st.farm, st.loop = (mid, loop) if dangerzones.for_map(mid) else (None, None)


def end(bot: Bot) -> None:
    """The farm is over: nothing is farmed inside any more."""
    st = hazards.state_of(bot)
    if st is not None:
        if st.state in (IN, LEAVING):
            stats.zone_farm_over(bot)      # (still inside: the results' visit ends with the farm)
        st.end_visit()
        st.farm, st.loop = None, None


def tick(bot: Bot, snap: dict[str, Any]) -> bool:
    """A farm's round (and a wait away from a boss): the visit's next step. True when something in
    the world changed (a walk, the beast, a wait): the loop reads it again."""
    st = hazards.state_of(bot)
    if st is None or st.farm is None:
        return False
    if st.take_off:
        _take_off_later(bot, st)
    mid = snap_map(snap)
    if not mid:
        return False
    if mid != st.farm:
        return _away(bot, st)
    zone = _zone(mid)
    if zone is None:
        return False
    if not enabled(bot):
        return _switched_off(bot, st)
    if st.state == IN:
        return _in(bot, st, snap, zone)
    if not st.looked:
        _first_look(bot, st, zone)
    if _talent(bot, st, zone):
        return _by_talent(bot, st, snap, zone)
    if st.state == RECHARGE:
        return _recharge(bot, st, snap, zone)
    if st.state == WANT:
        return _want(bot, st, snap, zone)
    return _out(bot, st, snap, zone)


def _away(bot: Bot, st: ZoneState) -> bool:
    """A wait away from a boss, on another map: a visit inside is over; a recharge goes on."""
    if st.state in (IN, LEAVING):
        moved_off(bot)
        return False
    if st.state not in (WANT, RECHARGE):
        return False
    zone = _zone(st.farm or 0)
    if zone is not None and _talent(bot, st, zone):
        _give_up(st)                        # (the talent needs no power: nothing is kept for the zone)
        return False
    return _keep_off(bot, st, _rows(bot))


def _switched_off(bot: Bot, st: ZoneState) -> bool:
    if st.state == IN:
        _leave_for(bot, st, "off")
    elif st.state != LEAVING:
        _give_up(st)         # (nothing is kept for a zone now)
    return False


def _give_up(st: ZoneState) -> None:
    """The way in is put off, not for the power: the beast is free again (one put on for the entry comes
    off once nothing attacks us)."""
    st.take_off, st.state, st.mounted, st.entry_until = st.take_off or st.mounted, OUT, False, 0.0
    st.off_since = None


def _first_look(bot: Bot, st: ZoneState, zone: dangerzones.Zone) -> None:
    """Once a farm: say when nothing can protect us there, so the player knows why we stay out."""
    st.looked = True
    talent = talent_active(bot, zone) if zone.talent else False
    if talent:
        return
    why = "agent"
    if bot.agent_sheet:
        beast, why = zone_beast(bot, _rows(bot), EXPIRY_ENTRY)
        if beast is not None or why == "cooldown":
            return          # (a cooldown runs out: we go in with that beast then)
    if zone.talent and talent is False:           # (unreadable: not said to be off)
        say_once(bot, st, ("talent", zone.name),
                  _("{what} isn't activated: staying out of {zone}", what=zone.talent, zone=zone.name))
    say_why(bot, st, zone, why)


def _talent(bot: Bot, st: ZoneState, zone: dangerzones.Zone) -> bool:
    if zone.talent is None:
        return False
    now = bot.clock.time()
    if now >= st.talent_read_at:
        st.talent_read_at, st.talent = now + READ_EVERY, talent_active(bot, zone)
    return st.talent is True


def _by_talent(bot: Bot, st: ZoneState, snap: dict[str, Any], zone: dangerzones.Zone) -> bool:
    """With the talent there is no beast and no power line: in once HP is up and it has been quiet."""
    if st.state != OUT:
        _give_up(st)
    prey = _prey(bot, st, snap, zone)
    me = snap["self"]
    hp, top = bot.own_hp(me)          # (no beast goes in here: a Swift one's empty HP isn't waited for)
    healthy = hp >= ENTER_HP * top
    if healthy and beasts.attacked_since(bot) >= ENTER_QUIET:
        _go_in(bot, st, zone, "talent", None)
        return False
    if not prey or not (healthy or has_red(bot)):
        return False
    if not healthy:
        _top_up(bot, me)
    return _hold(bot, st, snap, zone)


def _out(bot: Bot, st: ZoneState, snap: dict[str, Any], zone: dangerzones.Zone) -> bool:
    """Farming outside: a monster to farm in the zone asks for a visit with the beast - not while the
    last try is put off, nor while a wait for it would be for nothing (too little HP, no quiet moment
    just before and none now)."""
    if not bot.agent_sheet or bot.clock.time() < st.block_until or not _prey(bot, st, snap, zone):
        return False
    rows = _rows(bot)
    beast, why = zone_beast(bot, rows, EXPIRY_ENTRY)
    if beast is None:
        say_why(bot, st, zone, why)
    elif _hp_for_entry(bot, st, snap, zone, rows, beast) and (calm(bot) or not _no_quiet(bot, st)):
        st.state, st.beast = WANT, (beast["id"], str(beast["name"]))
    return False


def _hp_for_entry(bot: Bot, st: ZoneState, snap: dict[str, Any], zone: dangerzones.Zone,
                  rows: list[dict[str, Any]], beast: dict[str, Any]) -> bool:
    """HP enough to go in with this beast: a red potion to fill up with, or full as without it (it adds
    to the max only). Else said once."""
    if has_red(bot):
        return True
    me = snap["self"]
    top = me.get("maxhp", 0) or 1
    if riding_it(rows, beast["id"]):
        top -= float(beast.get("hp") or 0)
    if me.get("hp", 0) >= top:
        return True
    say_once(bot, st, ("hp", zone.name), _("not enough HP to go into {zone} yet", zone=zone.name))
    return False


def _no_quiet(bot: Bot, st: ZoneState) -> bool:
    """A wait for a quiet moment ran out lately: no new one for CALM_AGAIN (a quiet one is still
    taken)."""
    return st.hold_at is not None and CALM_WAIT < bot.clock.time() - st.hold_at <= CALM_WAIT + CALM_AGAIN


def _want(bot: Bot, st: ZoneState, snap: dict[str, Any], zone: dangerzones.Zone) -> bool:
    """Outside, on the way in: the beast kept off until the power is back, then put on once it is
    quiet. No beast is kept off for any other wait: nothing left to farm there, no way away from the
    zone, too little HP or no quiet moment give the visit up for now."""
    rows = _rows(bot)
    beast, why = zone_beast(bot, rows, EXPIRY_ENTRY)
    if beast is None:
        _give_up(st)
        say_why(bot, st, zone, why)
        return False
    st.beast = (beast["id"], str(beast["name"]))
    now = bot.clock.time()
    active = next((r for r in rows if r.get("active")), None)
    entry = now < st.entry_until and active is not None and active["id"] == beast["id"]
    if not entry:
        if _off_to_refill(bot, st, rows, active, beast):
            return True
        if not _power_back(bot, st, zone):
            return False
    _prey(bot, st, snap, zone)
    if (now - st.reason_at > REASON_FRESH or now < st.block_until
            or not _hp_for_entry(bot, st, snap, zone, rows, beast)):
        _give_up(st)
        return False
    if calm(bot):
        return _step_back(bot, st, snap, zone) or _enter(bot, st, zone, beast)
    if _no_quiet(bot, st):
        _give_up(st)
        return False
    return _hold(bot, st, snap, zone)


def _off_to_refill(bot: Bot, st: ZoneState, rows: list[dict[str, Any]], active: dict[str, Any] | None,
                   beast: dict[str, Any]) -> bool:
    """A beast that costs fusion power, on while it refills: off. The zone beast stays on only with the
    power back at the line."""
    if active is not None and not active.get("free") and active["id"] == beast["id"]:
        power = _read_power(bot, st, READ_EVERY)
        if power is not None and power >= lines(bot)[1] - POWER_TOL:
            st.off_since = None       # (it stays on: nothing to take off)
            return False
    return _keep_off(bot, st, rows)


def _power_back(bot: Bot, st: ZoneState, zone: dangerzones.Zone) -> bool:
    power = _read_power(bot, st, READ_EVERY)
    if power is None:
        say_once(bot, st, "power", _("fusion power can't be read - staying out of the zones"))
        return False
    back = lines(bot)[1]
    if power < back - POWER_TOL:
        say_waiting(bot, st, zone, power, back)
        return False
    return True


def calm(bot: Bot) -> bool:
    return (not bot.attackers() and bot.clock.time() - bot.last_combat >= beasts.AFTER_FIGHT
            and beasts.attacked_since(bot) >= ENTER_QUIET)


def _hold(bot: Bot, st: ZoneState, snap: dict[str, Any], zone: dangerzones.Zone) -> bool:
    """Ready but for a quiet moment: away from the zone's edge, and no new monster taken on for
    CALM_WAIT seconds (one striking us is still fought). True while holding (the farm loop looks
    again)."""
    now = bot.clock.time()
    if now < st.block_until or bosses.coming(bot, snap) is not None:
        return False               # (the way away from the zone failed just before; a boss comes first)
    if st.hold_at is None or now - st.hold_at > CALM_WAIT + CALM_AGAIN:
        st.hold_at = now
        say_once(bot, st, "quiet", _("waiting for a quiet moment"))
    if now - st.hold_at > CALM_WAIT:
        return False
    if _step_back(bot, st, snap, zone):
        return True
    if _struck(bot, snap):
        return False
    bot.sleep(0.5)
    return True


def _struck(bot: Bot, snap: dict[str, Any]) -> bool:
    """A monster still standing is striking us or our pet (attackers() keeps one just killed for a
    few seconds)."""
    hitting = bot.attackers()
    return any(e.get("id") in hitting and (e.get("hp") or 0) > 0 for e in snap.get("entities", ()))


def _step_back(bot: Bot, st: ZoneState, snap: dict[str, Any], zone: dangerzones.Zone) -> bool:
    """Into place first: the beast goes on ENTER_MARGIN cells from the zone and its margin at least,
    where no pulse reaches. True when we walked (or couldn't: a while before the next try)."""
    m = atlas.model(zone.map)
    here = hazards.cell_of(snap["self"])
    clear = zone.margin + ENTER_MARGIN
    if hazards.zone_distance(m, here) >= clear:
        return False
    cell = hazards.exit_cell(m, m, here, clear, set())
    if cell is not None:
        try:
            bot.walk_to(cell)
            return True
        except NoWay:
            pass
    _block(bot, st)
    return True


def _enter(bot: Bot, st: ZoneState, zone: dangerzones.Zone, beast: dict[str, Any]) -> bool:
    """The beast on (outside), checked, and in."""
    me = bot.me()
    hp, top = me.get("hp", 0), me.get("maxhp", 0) or 1
    if riding_it(_rows(bot), beast["id"]):
        full = top - float(beast.get("hp") or 0)     # on already: the max without it (the game adds its HP)
    else:
        full = top if hp >= top else None
    if not has_red(bot) and (full is None or hp < full):
        say_once(bot, st, ("hp", zone.name), _("not enough HP to go into {zone} yet", zone=zone.name))
        return False
    st.mounting = True
    try:
        if beasts.wear(bot, beast["id"]):
            st.mounted = True
            _confirm(bot, st, zone, beast, full)
        elif beasts.attacked_since(bot) >= beasts.QUIET:       # not an attack: the game refused it
            _refused(bot, st, zone, str(beast["name"]))
    finally:
        st.mounting = False
    return True


def _confirm(bot: Bot, st: ZoneState, zone: dangerzones.Zone, beast: dict[str, Any], full: float | None) -> None:
    """The beast is on: in only when the game shows it, the power is ENTER_OVER_EXIT over the leave
    line and HP is at ENTER_HP (red potions), or, without one, as full as before it went on."""
    bot.ask_sheet(force=True)
    power = fresh_power(bot)
    if not riding_it(_rows(bot), beast["id"]):
        _refused(bot, st, zone, str(beast["name"]))
        return
    if power is None or power < lines(bot)[0] + ENTER_OVER_EXIT:
        _abort(bot, st)
        return
    got = fill_hp(bot, full)
    if got == "attacked":
        st.entry_until = bot.clock.time() + ENTRY_KEEP     # fought off first, then looked at again
    elif got == "low":
        bot.log(_("not enough HP to go into {zone} yet", zone=zone.name))
        _abort(bot, st)
    elif _still_on(bot, beast):
        _go_in(bot, st, zone, "beast", beast)
    else:
        _abort(bot, st)


def _still_on(bot: Bot, beast: dict[str, Any]) -> bool:
    """Looked at again after filling HP (that wait runs our other jobs too, messages among them): the
    beast still on, and the power, when it can be read, over the leave line."""
    bot.ask_sheet(force=True)
    power = fresh_power(bot)
    return riding_it(_rows(bot), beast["id"]) and (power is None or power > lines(bot)[0])


def fill_hp(bot: Bot, full: float | None) -> str:
    """HP up to ENTER_HP with red potions while we wait outside (the beast raised the max, not HP):
    "ok", "attacked" or "low". Without a potion, being as full as before it went on is enough."""
    end = bot.clock.time() + FILL_WAIT
    while True:
        me = bot.look_after()
        hp, top = me.get("hp", 0), me.get("maxhp", 0) or 1
        if hp >= ENTER_HP * top:
            return "ok"
        if bot.attackers():
            return "attacked"
        key, name = bot.potion("hp")
        if not (key or name):
            return "ok" if full is not None and hp >= full else "low"
        if bot.clock.time() >= end:
            return "low"
        _top_up(bot, me)
        bot.sleep(0.5)


def has_red(bot: Bot) -> bool:
    """A red potion to drink (on a hotkey, or in the bag)."""
    key, name = bot.potion("hp")
    return bool(key or name)


def _top_up(bot: Bot, me: dict[str, Any]) -> None:
    """A red potion while HP is under ENTER_HP, as soon as its cooldown allows."""
    hp, top = me.get("hp", 0), me.get("maxhp", 0) or 1
    if hp >= ENTER_HP * top:
        return
    key, name = bot.potion("hp")
    if not (key or name):
        return
    _below, gap, _inf = bot.potion_plan("hp", top)
    if bot.clock.time() - bot.last_hp_key >= gap and (key or bot.bag_in_fight()):
        bot.log(_("HP {hp}/{max} ({pct}%) - {item}", hp=hp, max=top, pct=int(100 * hp / top), item=key or name))
        if bot.drink("hp", name, key):
            bot.last_hp_key = bot.clock.time()


def _refused(bot: Bot, st: ZoneState, zone: dangerzones.Zone, name: str) -> None:
    st.state = OUT
    _block(bot, st, beasts.REFUSED_FOR)
    bot.log(_("{beast} wouldn't go on - staying out of {zone}", beast=name, zone=zone.name), speak=True)


def _abort(bot: Bot, st: ZoneState) -> None:
    """Not going in after all: the beast off again, and a while before the next try."""
    st.state, st.entry_until, st.take_off, st.mounted, st.off_since = OUT, 0.0, True, False, None
    _block(bot, st)
    _take_off_later(bot, st)


def _block(bot: Bot, st: ZoneState, at_least: float = ENTER_BLOCK) -> None:
    """No new try for a while, twice as long each time. at_least: ENTER_BLOCK when we gave up ourselves
    (HP and fusion power need time to come back), beasts.REFUSED_FOR when the game refused the beast."""
    st.block_for = min(ENTER_BLOCK_MOST, max(st.block_for * 2, at_least))
    st.block_until = bot.clock.time() + st.block_for


def _go_in(bot: Bot, st: ZoneState, zone: dangerzones.Zone, how: str, beast: dict[str, Any] | None) -> None:
    """The zone is open from here on."""
    now = bot.clock.time()
    st.state, st.how, st.mid, st.kind, st.name = IN, how, zone.map, zone.kind, zone.name
    if beast is not None:
        st.beast = (beast["id"], str(beast["name"]))
    if how == "beast":
        st.take_off = False              # (with the talent, a beast put on for an entry still comes off)
    st.due, st.entry_until, st.hold_at, st.block_for, st.off_since = "", 0.0, None, 0.0, None
    st.entered_at = st.reason_at = st.power_at = st.talent_at = st.read_done = now
    st.read_at, st.alarm, st.drops = now, -math.inf, []       # (read at once, not in a few seconds)
    st.untold = True
    _tell_in(bot, st)


def _tell_in(bot: Bot, st: ZoneState, me: dict[str, Any] | None = None) -> None:
    """The word of going into a zone, and its entry in the results. With the talent it opens wherever we
    are (at a farm's start, say): said and counted once we stand in it."""
    if st.how == "talent":
        me = bot.me() if me is None else me
        if st.mid is None or atlas.model(st.mid).in_zone(float(me["x"]), float(me["y"])) is None:
            return
    st.untold = False
    if st.mid is not None:
        stats.zone_entered(bot, st.mid)
    key = ("in", st.name)
    bot.log(_("in {zone}, protected by {what}", zone=st.name, what=_what(st)), speak=key not in st.said)
    st.said.add(key)


def _what(st: ZoneState) -> str:
    """What protects us: the beast's name, or the talent's."""
    if st.how == "beast" and st.beast:
        return st.beast[1]
    return next((z.talent for z in dangerzones.for_map(st.mid or 0) if z.talent), "")


def _recharge(bot: Bot, st: ZoneState, snap: dict[str, Any], zone: dangerzones.Zone) -> bool:
    """After low power: the beast off until the power is back to the line."""
    if _keep_off(bot, st, _rows(bot)):
        return True
    _prey(bot, st, snap, zone)
    back = lines(bot)[1]
    power = _read_power(bot, st, RECHARGE_READ)
    if power is None:
        return False
    if power >= back - POWER_TOL:
        st.state = WANT if bot.clock.time() - st.reason_at <= REASON_FRESH else OUT
        st.hold_at = None
    else:
        say_waiting(bot, st, zone, power, back)
    return False


def _read_power(bot: Bot, st: ZoneState, every: float) -> float | None:
    now = bot.clock.time()
    if now >= st.power_read_at:
        st.power_read_at = now + every
        bot.ask_sheet(force=True)
        st.power = fresh_power(bot)
    return st.power


def _keep_off(bot: Bot, st: ZoneState, rows: list[dict[str, Any]]) -> bool:
    """A beast that costs fusion power, on while it refills for a zone: off, once nothing attacks us (it
    keeps our HP and damage up meanwhile) - or OFF_WAIT after it first was to come off: in a busy spot
    something nearly always attacks, and on, it would never refill."""
    active = next((r for r in rows if r.get("active")), None)
    if active is None or active.get("free"):
        if rows:                        # (an unreadable list tells nothing)
            st.off_since = None
        return False
    now = bot.clock.time()
    if st.off_since is None:
        st.off_since = now
    if now < st.take_off_at or (bot.attackers() and now - st.off_since < OFF_WAIT) or _by_a_zone(bot):
        return False
    st.take_off_at, st.off_since = now + TAKE_OFF_AGAIN, None
    if beasts.take_off(bot):
        forget_hp(bot, st)
    return True


def _take_off_later(bot: Bot, st: ZoneState, urgent: bool = False) -> None:
    """The zone beast off, outside: at once when urgent, else once nothing attacks us."""
    now = bot.clock.time()
    if not st.take_off or now < st.take_off_at or (not urgent and bot.attackers()) or _by_a_zone(bot):
        return
    rows = _rows(bot)
    if not rows:
        return                     # (the list can't be read: looked at again later)
    if st.beast is None or not riding_it(rows, st.beast[0]):
        st.take_off = False
        return
    st.take_off_at = now + TAKE_OFF_AGAIN
    if beasts.take_off(bot):
        st.take_off = False
        forget_hp(bot, st)


def _by_a_zone(bot: Bot) -> bool:
    """Dead, or in a zone or its margin: no beast comes off there."""
    me = bot.me()
    if me.get("hp", 1) <= 0:
        return True
    mid = bot.map_id()
    zones = dangerzones.for_map(mid)
    return bool(zones) and hazards.zone_distance(atlas.model(mid), hazards.cell_of(me)) <= zones[0].margin


def forget_hp(bot: Bot, st: ZoneState) -> None:
    """The beast coming off lowers max HP, and HP is capped to it: that fall is no hit."""
    st.hp, st.top, st.drops = None, None, []
    bot.hp_seen = None


def riding_it(rows: list[dict[str, Any]], beast_id: int) -> bool:
    return any(r.get("active") and r.get("id") == beast_id for r in rows)


# ------------------------------------------------------------------ inside

def _in(bot: Bot, st: ZoneState, snap: dict[str, Any], zone: dangerzones.Zone) -> bool:
    if st.due:
        me = snap["self"]
        if not hazards.due_now(bot, st) or atlas.model(zone.map).in_zone(float(me["x"]), float(me["y"])) is not None:
            return False          # (the guard walks us out, once a fight may end)
        left(bot)
        return True
    if (not _prey(bot, st, snap, zone) and st.how == "beast"
            and bot.clock.time() - max(st.reason_at, bot.resumed_at) > IDLE_LEAVE):
        _leave_for(bot, st, "idle")
    return False


def watch(bot: Bot, me: dict[str, Any]) -> None:
    """Every look_after while inside: a reason to leave. Read every READ_EVERY seconds, and at once
    after a pause or a reconnect."""
    st = hazards.state_of(bot)
    if st is None or st.state != IN or me.get("hp", 1) <= 0:
        return
    mid = getattr(bot, "_snap_map_id", None)
    if mid and mid != st.mid:
        return                                # (moved off: the next round ends the visit)
    if st.walking and st.mid is not None and atlas.model(st.mid).in_zone(float(me["x"]), float(me["y"])) is not None:
        st.reached = True
    if st.untold:
        _tell_in(bot, st, me)
    if st.alarm >= st.entered_at:
        _surprise(bot, st, me)
    if st.how == "beast" and not st.walking and me.get("hp", 0) < LOW_HP * (me.get("maxhp") or 0):
        _hurt(bot, st)      # (less time exposed in a fight; Walk to never fights)
    now = bot.clock.time()
    if now < st.read_at and getattr(bot, "resumed_at", 0.0) <= st.read_done:
        return
    st.read_at, st.read_done = now + READ_EVERY, now
    if st.how != "beast":
        _read_talent(bot, st)
    elif not _talent_takes_over(bot, st):
        _read_beast(bot, st, me)


def _talent_takes_over(bot: Bot, st: ZoneState) -> bool:
    """A visit on a beast whose zone's talent is on now (turned on meanwhile, or read at last): the
    talent protects from here on - no power line, no beast to lose. A beast we put on for it comes off
    once outside, as after any entry by the talent. True when so."""
    zone = _zone(st.mid) if st.mid is not None else None
    if zone is None or zone.talent is None or talent_active(bot, zone) is not True:
        return False
    st.how, st.talent_at = "talent", bot.clock.time()
    st.take_off, st.mounted = st.take_off or st.mounted, False
    if st.due in _BEAST_REASONS:
        st.due, st.due_at = "", -math.inf
    return True


def fought(bot: Bot, mob: dict[str, Any]) -> None:
    """A fight with a monster in the zone we farm has ended: there was one to farm there a moment ago
    (the farm's rounds don't run during a fight)."""
    st = hazards.state_of(bot)
    if st is None or st.state != IN or st.mid is None or not picking.placed(mob, {}):
        return
    if atlas.model(st.mid).in_zone(mob["x"], mob["y"]) is not None:
        st.reason_at = bot.clock.time()


def _surprise(bot: Bot, st: ZoneState, me: dict[str, Any]) -> None:
    """A big hit nobody cast, in the zone or close to it: the beast or the talent looked at at once,
    and gone, we leave. Still there, the hit came from something else: a protection never fails."""
    st.alarm = -math.inf
    if st.mid is None or hazards.zone_distance(atlas.model(st.mid), hazards.cell_of(me)) > hazards.NEAR:
        return
    if st.how == "beast":
        if (st.beast is None or not riding_it(_rows(bot), st.beast[0])) and not _talent_takes_over(bot, st):
            _leave_for(bot, st, "beast")
        return
    zone = _zone(st.mid)
    if zone is not None and talent_active(bot, zone) is not True:
        _leave_for(bot, st, "talent")


def _hurt(bot: Bot, st: ZoneState) -> None:
    """HP low inside on a beast: out. A walk out for low power waiting for the fight's end waits no
    longer (and stays one for power: the recharge follows)."""
    if st.due == "power" and st.due_at > -math.inf:
        st.due_at = -math.inf
        bot.log(_(DUE_LINES["hp"], zone=st.name))
    _leave_for(bot, st, "hp")


def _read_beast(bot: Bot, st: ZoneState, me: dict[str, Any]) -> None:
    if not st.free:                       # (a free beast never comes off for want of power)
        _read_inside_power(bot, st, me)
    rows = _rows(bot)                     # (an unreadable list: asked once more)
    on = next((r for r in rows if st.beast is not None and r.get("active") and r.get("id") == st.beast[0]), None)
    if on is None:
        _leave_for(bot, st, "beast")
    elif not lasts(on, clock_for(bot), EXPIRY_LEAVE):
        _leave_for(bot, st, "expiring")


def _read_inside_power(bot: Bot, st: ZoneState, me: dict[str, Any]) -> None:
    now = bot.clock.time()
    power = fresh_power(bot, me)
    bot.ask_sheet()                       # (its answer is read at the next look)
    if power is not None:
        st.power, st.power_at = power, now
        if power <= lines(bot)[0]:
            _leave_for(bot, st, "power")
    elif now - max(st.power_at, bot.resumed_at) > STALE:
        _leave_for(bot, st, "unread")


def _read_talent(bot: Bot, st: ZoneState) -> None:
    zone = _zone(st.mid) if st.mid is not None else None
    if zone is None:
        return
    got = talent_active(bot, zone)
    now = bot.clock.time()
    if got:
        st.talent_at = now
    elif got is False or now - max(st.talent_at, bot.resumed_at) > STALE:
        _leave_for(bot, st, "talent")


def _leave_for(bot: Bot, st: ZoneState, why: str) -> None:
    """A reason to leave the zone: the guard walks us out (engine/hazards). Low power alone lets a
    fight under way end first."""
    if st.due in _URGENT or (st.due and why not in _URGENT):
        return
    st.due, st.due_at = why, bot.clock.time()
    bot.log(_(DUE_LINES[why], n=int(st.power or 0), zone=st.name, what=_what(st),
              beast=st.beast[1] if st.beast else ""))


def adopt(bot: Bot, mid: int) -> bool:
    """Found inside the zone of the farmed map already protected (a pull, a teleport, a step by hand):
    farmed there from now on instead of walked out. True when so."""
    st = hazards.state_of(bot)
    now = bot.clock.time()
    if st is None or st.farm != mid or st.state in (IN, LEAVING) or not enabled(bot) or now < st.adopt_at:
        return False
    if getattr(bot, "traveling", False) or getattr(bot, "coming", False):
        return False          # on the way elsewhere (a trip, a `come`): out, not settled in
    st.adopt_at = now + ADOPT_EVERY
    zone = _zone(mid)
    if zone is None:
        return False
    if zone.talent and talent_active(bot, zone) is True:
        _go_in(bot, st, zone, "talent", None)
        return True
    if not bot.agent_sheet:
        return False
    rows = _rows(bot)
    beast, _why = zone_beast(bot, rows, EXPIRY_ENTRY)
    if beast is None or not riding_it(rows, beast["id"]):
        return False
    bot.ask_sheet(force=True)
    power = fresh_power(bot)
    if power is None or power <= lines(bot)[0]:
        return False
    st.power, st.mounted = power, False
    _go_in(bot, st, zone, "beast", beast)
    return True


# ------------------------------------------------------------------ the visit's end

def left(bot: Bot) -> None:
    """Out of the zone (or off its map): the visit is over. The zone beast comes off; low power starts
    a recharge. Walk to's own visit only ends: its beast is the travel one."""
    st = hazards.state_of(bot)
    if st is None or st.state not in (IN, LEAVING):
        return
    why, how, mounted, now = st.due or "trip", st.how, st.mounted, bot.clock.time()
    if st.walking:
        st.walk_ended = why
        st.end_visit()
        return
    st.end_visit()
    stats.zone_left(bot, low_power=why == "power")
    if why in ("power", "unread"):
        st.state, st.power_read_at = RECHARGE, now + RECHARGE_READ
        if why == "unread":          # (what was read before tells nothing now: read afresh)
            st.power, st.power_read_at = None, -math.inf
    if how == "beast" and (why != "trip" or mounted):     # (a trip keeps a beast we didn't put on)
        st.take_off = True
        # at once for low power and for a trip (it is on our way out); else once nothing attacks us
        _take_off_later(bot, st, urgent=why in ("power", "unread", "trip"))


def interrupted(bot: Bot) -> None:
    """The character has to be elsewhere (a trip, a pull into the zone) while waiting to go in: the
    visit starts over once back, and a beast we put on for it comes off."""
    st = hazards.state_of(bot)
    if st is None or st.state != WANT:
        return
    mounted = st.mounted
    st.end_visit()
    if mounted:
        st.take_off = True
        _take_off_later(bot, st)


def moved_off(bot: Bot) -> None:
    """On another map while inside (a stone, a door): that visit is over."""
    st = hazards.state_of(bot)
    if st is not None and st.state in (IN, LEAVING):
        st.due = st.due or "trip"
        stats.zone_left(bot, low_power=st.due == "power", gone=True)     # (when we left isn't known)
        left(bot)


# ------------------------------------------------------------------ the farm, inside

def loop_now(bot: Bot, loop: list[tuple[int, int]] | None) -> list[tuple[int, int]] | None:
    """The ready loop as drawn, through the zone, while we farm it."""
    st = hazards.state_of(bot)
    if st is None or st.state != IN or not st.loop:
        return loop
    return st.loop


def patrol_area(bot: Bot, area: Sequence[float] | None) -> Sequence[float] | None:
    """With a beast, the random patrol keeps to the zone: its fusion power is spent for it."""
    st = hazards.state_of(bot)
    if st is None or st.state != IN or st.how != "beast" or st.mid is None:
        return area
    ys, xs = np.nonzero(atlas.model(st.mid).zone)
    if not xs.size:
        return area
    box = (float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()))
    if area is None:
        return box
    cut = (max(box[0], area[0]), max(box[1], area[1]), min(box[2], area[2]), min(box[3], area[3]))
    return cut if cut[0] <= cut[2] and cut[1] <= cut[3] else area


def outside(bot: Bot) -> Callable[[dict[str, Any]], bool] | None:
    """While in the zone with a beast: whether a monster stands outside it (targets() takes those
    in the zone first). None otherwise."""
    st = hazards.state_of(bot)
    if st is None or st.state != IN or st.how != "beast" or st.mid is None:
        return None
    m = atlas.model(st.mid)
    return lambda e: m.in_zone(float(e["x"]), float(e["y"])) is None


# ------------------------------------------------------------------ a monster to farm there

def _prey(bot: Bot, st: ZoneState, snap: dict[str, Any], zone: dangerzones.Zone) -> bool:
    """A monster the farm would fight stands alive in the zone, within reach with it open; looked for
    every PREY_EVERY seconds."""
    now = bot.clock.time()
    if now - st.prey_at >= PREY_EVERY:
        st.prey_at, st.prey = now, _find_prey(bot, snap, zone)
    if st.prey:
        st.reason_at = now
    return st.prey


def _find_prey(bot: Bot, snap: dict[str, Any], zone: dangerzones.Zone) -> bool:
    m = atlas.model(zone.map)
    there = {e["id"] for e in snap.get("entities", ())
             if e.get("kind") == "monster" and isinstance(e.get("id"), int) and picking.placed(e, {})
             and m.in_zone(e["x"], e["y"]) is not None}
    if not there:
        return False
    walk = _walk_through(snap, zone)
    if walk is None:
        return False
    area, only, skip, avoid = bot.farm_filter or (None, "", "", [])
    rules = picking.Rules(area=area, only=only, skip=skip, avoid_rects=avoid, no_go=tuple(bot.spot_no_go),
                          boss_keep=bot.p.get("boss_distance", 40),
                          skip_elites=bool(bot.p.get("skip_demonized_elites")),
                          elites=bosses.elites_in_sight(bot, snap))
    held: dict[int, float] = bot.__dict__.get("zone_held", {})     # (held only while the zone is closed)
    notes = picking.Notes(now=bot.clock.time(), skip={k: v for k, v in bot.skip.items() if k not in held},
                          kinds=bot.skip_names)
    got = picking.choose(snap, rules, notes, walk=walk, doomed=lambda e, steps: False, not_monsters=skill_things())
    return any(e["id"] in there for e in got.targets)


def _walk_through(snap: dict[str, Any],
                  zone: dangerzones.Zone) -> Callable[[dict[str, Any], float | None], float] | None:
    """Walking steps from us with the zone open, for picking.choose (math.inf out of reach)."""
    opened = atlas.open_model(zone.map, frozenset((zone.kind,)))
    me = snap["self"]
    here = (int(me["x"]), int(me["y"]))
    src = here if opened.ok(*here) else opened.nearest_walkable(here[0], here[1], 4)
    if not src:
        return None
    field = opened.steps_arr(src, limit=REACH_STEPS)

    def walk(e: dict[str, Any], limit: float | None) -> float:
        cell = (int(round(e["x"])), int(round(e["y"])))
        if not opened.ok(*cell):
            near = opened.nearest_walkable(cell[0], cell[1], 3)
            if near is None:
                return math.inf
            cell = near
        d = int(field[cell[1] * opened.W + cell[0]])
        return math.inf if d < 0 or (limit is not None and d > limit) else float(d)
    return walk


def only_inside(bot: Bot, snap: dict[str, Any]) -> str | None:
    """The danger zone's name when every monster in sight that the farm could otherwise fight stands
    in one we keep out of, else None (engine/watchdog says it): targets()'s rules, the farm's
    filters too, with the zone open to the walk. What is held for a while against a monster standing
    in it, or against one for being behind it, doesn't count. None as well with no such monster at
    all, and while we farm the zone protected. The patrol's chase range is not applied: a monster
    further off is still one left outside. Nothing is read on a map without a zone."""
    zone = _zone(snap_map(snap) or 0)
    if zone is None:
        return None
    monsters = [e for e in snap.get("entities", ())
                if e.get("kind") == "monster" and isinstance(e.get("id"), int)]
    inside = hazards.monsters_inside(bot, snap, monsters)
    through = _walk_through(snap, zone) if inside else None
    if through is None:
        return None
    me = snap["self"]
    area, only, skip, avoid = bot.farm_filter or (None, "", "", [])
    rules = picking.Rules(area=area, only=only, skip=skip, avoid_rects=avoid, no_go=tuple(bot.spot_no_go),
                          boss_keep=bot.p.get("boss_distance", 40),
                          skip_elites=bool(bot.p.get("skip_demonized_elites")),
                          elites=bosses.elites_in_sight(bot, snap))
    free = inside | set(bot.__dict__.get("zone_held", ()))
    notes = picking.Notes(now=bot.clock.time(), hitting=frozenset(bot.attackers()), kinds=bot.skip_names,
                          skip={k: v for k, v in bot.skip.items() if k not in free},
                          walk_failed=getattr(bot, "walk_failed", {}))
    got = picking.choose(snap, rules, notes, walk=lambda e, lim: min(bot.walk_dist(snap, e, lim), through(e, lim)),
                         doomed=lambda e, steps: bot.doomed(e, me, steps), not_monsters=skill_things())
    return zone.name if got.targets and all(m["id"] in inside for m in got.targets) else None


# ------------------------------------------------------------------ what is said

def say_once(bot: Bot, st: ZoneState, key: object, line: str) -> None:
    """Said aloud once a run, then not again."""
    if key not in st.said:
        st.said.add(key)
        bot.log(line, speak=True)


def say_why(bot: Bot, st: ZoneState, zone: dangerzones.Zone | dangerzones.PoisonedMap, why: str) -> None:
    """Why no beast takes us in."""
    if why == "cooldown":
        return                    # it just runs out
    if why == "agent" and getattr(bot, "agent_version", 0) >= AGENT_SHEET:
        line = _("fusion power can't be read - staying out of {zone}", zone=zone.name)
    elif why == "agent":          # (only an agent too old is named for it)
        line = _("fusion power can't be read (the game's agent is too old: update it) - staying out of the zones")
    elif why.startswith("swift:"):
        line = _("{beast} is a Swift: its skills would be off - not used in {zone}", beast=why[6:], zone=zone.name)
    elif why.startswith("unknown:"):
        line = _("{beast} isn't in the bot's list of fusion beasts yet - not used in {zone}", beast=why[8:],
                 zone=zone.name)
    elif why.startswith("expiring:"):
        line = _("{beast} expires soon - not used in {zone}", beast=why[9:], zone=zone.name)
    else:
        line = _("choose a Fierce fusion beast to fight in {zone}", zone=zone.name)
    say_once(bot, st, (why.split(":")[0], zone.name), line)


def say_waiting(bot: Bot, st: ZoneState, zone: dangerzones.Zone | dangerzones.PoisonedMap, power: float,
                back: float) -> None:
    """Said once a run, then in the log every SAY_WAIT_EVERY seconds."""
    now = bot.clock.time()
    key = ("waiting", zone.name)
    if key in st.said and now - st.said_waiting_at < SAY_WAIT_EVERY:
        return
    st.said_waiting_at = now
    bot.log(_("fusion power {n}: waiting for {back} before going into {zone}", n=int(power), back=int(round(back)),
              zone=zone.name), speak=key not in st.said)
    st.said.add(key)
