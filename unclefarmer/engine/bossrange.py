"""Keeping our distance from a boss we fight (the Bosses tab: boss_fight_keep, boss_fight_steps).

The boss skills that hurt reach 15 yards or less and a ranged attack reaches 20, so a character that
fights from afar is safest about 19 steps off. With the box ticked, a boss being fought that comes
closer than the steps kept less SLACK sends us to a spot at those steps round it - behind it and to
its sides as much as on our side - with a clear shot, by a way that doesn't pass near it (keepoff);
with no such spot, to the furthest one with a clear shot we can reach so, and the fight goes on from
there. A boss: a field boss when "Keep away from bosses" is off, or a dungeon boss (any of the
game's super monsters). Melee characters are left as they are. A boss that keeps up with us is fought
where we stand for a while, the class's shield raised, and the walking isn't counted in the fight's
time.

While following a player, a healer only too, a boss the team is on is kept off between fights as well
(by_player): never walked up to, even beside the player, our spot within the reach of the heals where
one is (the player first, then the team, here and in a fight's moves), and the walks go round it
(engine/follow). A walk to a place by such a boss ends at the steps kept (held_off), and the player
asking us to `come` is walked up to as before. A field boss counts then whatever "Keep away from
bosses" says: nothing walks away from it while following.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable, Generator
from typing import TYPE_CHECKING, Any

import numpy as np

from . import bosses, classplay, combat, followopts, hazards, keepoff, pets, teamheal, xpcard
from ..i18n import _
from .botparts.base import MOVE_SHOT_REACH, NPC_HP, NoWay, snap_map

if TYPE_CHECKING:
    from ..atlaslib import Cell, MapModel
    from .bot import Bot
    from .combat import Press, SkillBook

STEPS, STEPS_LEAST, STEPS_MOST = 19, 5, 30     # the steps kept: the default, and the window's bounds
SLACK = 2.0        # moved once the boss is this much closer than the steps kept
EDGE = 0.5         # kept this far inside our reach when the steps chosen are further than that
GAP = 1.5          # seconds fought from a spot before another move
STAY = 4.0         # nowhere better to go (or stuck on the way): not looked again for this long
CROWD = 8.0        # another monster this close to a spot counts against it
GAIN = 2.0         # a spot short of the steps kept must take us at least this much further off
WALK_MOST = 3      # the walk to a spot: at most this many times the steps kept (and never under 30)
CAUGHT = 3.0       # the boss back too close this soon after a move has kept up with us...
CAUGHT_MOST = 3    # ... and after this many moves in a row of that, we fight where we stand
REST = 20.0        # ... for this long
HEAL_STOPS = 3     # a walk to a spot lets its keys go for a waiting pet or team heal this often at most
REPORT_SLACK = 0.5  # a cast report stamped this little before our press is still its answer
FOLLOW_RING = 3.0  # following: spots are looked for this far past the steps kept round a boss


def _chosen(p: dict[str, Any]) -> int:
    """The character's steps, within the window's bounds (a value that is no number: the default)."""
    v = p.get("boss_fight_steps", STEPS)
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
        return STEPS
    return min(STEPS_MOST, max(STEPS_LEAST, int(v)))


def kept(bot: Bot) -> float | None:
    """The steps to keep from a boss we fight, just inside our reach when that is shorter; None with
    the box unticked, or for a character that fights from close by (a melee class, a short reach)."""
    if not bot.p.get("boss_fight_keep"):
        return None
    reach = bot.reach()               # (reads the skills first: the class is known after)
    if _close(reach, bot.skillbook):
        return None
    return float(min(_chosen(bot.p), math.floor(reach - EDGE)))


def _melee(sb: SkillBook | None) -> bool:
    """A melee class, as far as its skills tell."""
    return sb is not None and sb.ok and classplay.of(sb.cls).style == "melee"


def _close(reach: float, sb: SkillBook | None) -> bool:
    """It fights from close by: a short reach, or a melee class."""
    return reach < MOVE_SHOT_REACH or _melee(sb)


def tell_close_fighter(bot: Bot, healing: bool = False) -> None:
    """At a run's start, with the box ticked: a character that fights from close by is told once that it
    changes nothing. Its skills are read quietly, and not kept, when the run has none read yet; nothing
    is said when they can't tell (none read on its keys, no reach typed). healing: the run only follows,
    healing only - the distance is then kept whatever the reach, so only a melee class is told."""
    if not bot.p.get("boss_fight_keep"):
        return
    sb = bot.skillbook
    if sb is None and bot.p.get("smart_skills", True):
        sb = combat.SkillBook(bot, quiet=True)
    typed = bot.p.get("attack_range", "auto")
    if isinstance(typed, (int, float)) and typed > 0:
        reach = float(typed)
    elif sb is not None and not sb.ok:
        return
    else:
        reach = combat.book_reach(sb)
    if _melee(sb) if healing else _close(reach, sb):
        bot.log(_("\"Keep my distance while fighting a boss\" changes nothing for this character: it fights "
                  "from close by"), speak=True)


def in_fight(bot: Bot, snap: dict[str, Any], mid: int) -> tuple[dict[str, Any], float] | None:
    """(the boss, the steps to keep from it) of a fight on monster mid; None without a boss in it or
    with nothing to keep (kept). Steps chosen beyond our reach are said once, with the first boss."""
    keep = kept(bot)
    boss = fought(bot, snap, mid) if keep is not None else None
    if keep is None or boss is None:
        return None
    chosen, reach = _chosen(bot.p), bot.reach()
    if chosen > reach and not bot.__dict__.get("boss_range_beyond_told"):
        bot.__dict__["boss_range_beyond_told"] = True
        bot.log(_("{steps} steps from a boss is beyond our reach of {reach} - keeping {kept} steps from it",
                  steps=chosen, reach="%g" % reach, kept=int(keep)), speak=True)
    return boss, keep


def _in_dungeon(bot: Bot, snap: dict[str, Any]) -> bool:
    return bool(getattr(bot, "in_instance", False)) or xpcard.dungeon_map(snap_map(snap))


def is_one(bot: Bot, e: dict[str, Any], dungeon: bool) -> bool:
    """A living boss we keep our distance from while fighting it: in a dungeon any super monster,
    elsewhere a field boss when "Keep away from bosses" is off (else it is walked away from) or while
    following a player (nothing walks away from it then)."""
    if (e.get("hp") or 0) <= 0:
        return False
    if dungeon:
        return bosses.is_dungeon_boss(e)
    return bosses.is_boss(e) and bool(not bot.p.get("boss_distance", 40) or getattr(bot, "following", None))


def _all(bot: Bot, snap: dict[str, Any]) -> list[dict[str, Any]]:
    dungeon = _in_dungeon(bot, snap)
    return [e for e in snap.get("entities", ()) if is_one(bot, e, dungeon)]


def _far(e: dict[str, Any], me: dict[str, Any]) -> float:
    return math.hypot(e["x"] - me["x"], e["y"] - me["y"])


def fought(bot: Bot, snap: dict[str, Any], mid: int) -> dict[str, Any] | None:
    """The nearest boss of the fight on monster mid: that monster when it is one, a boss striking us,
    or in a dungeon (or while following) one already hurt that we see (the team is on it; one behind a
    wall is left there: walking into its sight could wake it). None: no boss in this fight."""
    found = _all(bot, snap)
    if not found:
        return None
    hitting = bot.attackers()
    team = _in_dungeon(bot, snap) or bool(getattr(bot, "following", None))
    mid_map = snap_map(snap)
    engaged = [e for e in found if e["id"] == mid or e["id"] in hitting
               or (team and e["hp"] < (e.get("maxhp") or 0) and bot.clear_shot(snap["self"], e, mid_map))]
    return min(engaged, key=lambda e: _far(e, snap["self"]), default=None)


def step(bot: Bot, snap: dict[str, Any], mid: int | None, boss: dict[str, Any], keep: float,
         find: Callable[[], Cell | None] | None = None) -> bool:
    """The boss come closer than the steps kept less SLACK: to a spot at those steps from it. True
    when we walked (the fight looks again). Not while we can't walk (speed 0: a stun, a root), nor
    for REST after CAUGHT_MOST moves the boss caught up at once (said, and the class's shield raised:
    _raise_shield). find: between fights while following (by_player), where to go (mid None)."""
    now = bot.clock.time()
    dist = _far(boss, snap["self"])
    if (dist >= keep - SLACK or now < bot.__dict__.get("boss_range_next", 0.0)
            or snap["self"].get("speed") == 0):
        return False
    arrived = bot.__dict__.get("boss_range_arrived", -math.inf)
    caught = bot.__dict__.get("boss_range_caught", 0) + 1 if now - arrived <= CAUGHT else 0
    if caught >= CAUGHT_MOST:
        bot.__dict__["boss_range_next"], bot.__dict__["boss_range_caught"] = now + REST, 0
        _tell_once(bot, snap, boss, "caught",
                   _("{boss} keeps up with us - staying where we are for a while", boss=boss["name"])
                   if find else
                   _("{boss} keeps up with us - fighting it where we stand for a while", boss=boss["name"]))
        _raise_shield(bot, snap, boss)
        return False
    cell = find() if find else spot(bot, snap, mid, boss, keep)
    if cell is None:
        bot.__dict__["boss_range_next"] = now + STAY      # stuck against a wall: fought from here
        return False
    _tell_once(bot, snap, boss, "moving",
               _("{boss} (a boss) is {n} steps away - moving to keep {kept} steps from it",
                 boss=boss["name"], n=int(dist), kept=int(keep))
               if find else
               _("{boss} (a boss) is {n} steps away - moving to keep {kept} steps from it while we fight",
                 boss=boss["name"], n=int(dist), kept=int(keep)))
    walked = _walk(bot, cell, mid, boss, keep)
    bot.__dict__["boss_range_arrived"], bot.__dict__["boss_range_caught"] = bot.clock.time(), caught
    bot.__dict__["boss_range_next"] = bot.clock.time() + (STAY if walked == "stuck" else GAP)
    return True


def _raise_shield(bot: Bot, snap: dict[str, Any], boss: dict[str, Any]) -> None:
    """We stop to stand against it, the boss having caught up: the class's shield goes up now
    (SkillBook.stand_shield), once the global cooldown from our last cast is over, pressed until the
    game casts it as a fight's skills are (once, for a silent one that can't be heard, or with
    press_burst off)."""
    sb = bot.skillbook
    if not bot.p.get("smart_skills", True) or sb is None or not sb.ok or bot.dialog().get("open"):
        return
    me_id = snap["self"].get("id")
    sb.read_casts(me_id)
    x = sb.stand_shield(snap["self"], bot.clock.time())
    if x is None:
        return
    name = x["name"]
    burst = bool(sb.confirm and bot.p.get("press_burst", True)
                 and (name not in sb.class_play.sounds or sb.silent(name)))
    if not x.get("no_gcd"):
        since = bot.clock.time()
        bot.sleep(max(sb.ready_in(since, burst=burst), 0.0 if burst else sb.early_wait(x, since)))
        sb.read_casts(me_id)
        if sb.downed.get(boss["id"], -1.0) >= since:
            return             # it died while we waited: nothing to shield from
    press = sb.press_support(x, bot.clock.time(), repeated=burst)
    if press is None:
        return
    sb.buff_tried[name] = bot.clock.time()      # (as the fight's own presses of it: not again at once)
    bot.log(_("{skill} as we stop to stand against {boss}", skill=press[1], boss=boss["name"]))
    if not burst:
        bot.key(press[0])
        return
    try:
        bot.burst_skill = name
        bot.burst(press[0], me_id, sb.burst_time(name))
    finally:
        bot.burst_skill = None


def _tell_once(bot: Bot, snap: dict[str, Any], boss: dict[str, Any], what: str, line: str) -> None:
    """A line said once a boss for each thing it says; the moves after that go unsaid."""
    told: set[tuple[Any, int, str]] = bot.__dict__.setdefault("boss_range_told", set())
    if (snap_map(snap), boss["id"], what) in told:
        return
    told.add((snap_map(snap), boss["id"], what))
    bot.log(line, speak=True)


class _Ground:
    """Where we don't go to keep our distance: doors, ledges, the player's no-go circles, the
    demonized elites left alone, the elite zones the plan keeps out of, and out of the farm's area
    (danger zones are walls on the model already, hazards.ground)."""

    def __init__(self, bot: Bot, m: MapModel, snap: dict[str, Any]) -> None:
        self.m = m
        elites = bosses.elites_in_sight(bot, snap)
        if elites:
            fought_bosses = {e["id"] for e in _all(bot, snap)} | set(bot.attackers())
            elites = [e for e in elites if e["id"] not in fought_bosses]
        self.circles = bosses.player_no_go(bot) + [(e["x"], e["y"], float(bosses.ELITE_KEEP)) for e in elites]
        farm = getattr(bot, "farm_filter", None)
        zone = getattr(bot, "boss_zone", None)
        boss_rects = list(zone.rects) if zone is not None else []
        # the farm's rects to keep out of, its boss zones aside: the boss we fight may stand in one
        self.rects = [r for r in farm[3] if r not in boss_rects] if farm else []
        area = farm[0] if farm and not getattr(bot, "in_instance", False) else None
        # (3 tiles of slack, as the targets have)
        self.area = (area[0] - 3, area[1] - 3, area[2] + 3, area[3] + 3) if area else None

    def _door(self, x: int, y: int) -> bool:
        return bool(self.m.portal[max(0, y - 1):y + 2, max(0, x - 1):x + 2].any())

    def may_stand(self, x: int, y: int) -> bool:
        if not self.m.ok(x, y) or self.m.directional[y, x] or self._door(x, y):
            return False
        if any(math.hypot(x - cx, y - cy) <= r for cx, cy, r in self.circles):
            return False
        if any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for r in self.rects):
            return False
        a = self.area
        return a is None or (a[0] <= x <= a[2] and a[1] <= y <= a[3])

    def path(self, here: Cell, most: int) -> MapModel:
        """The map to walk on, within most of here: the doors walls, and so are the circles, the
        zones and the ground out of the area. One we stand in we may walk out of, never further in."""
        hx, hy = here
        x0, x1 = max(0, hx - most), min(self.m.W - 1, hx + most)
        y0, y1 = max(0, hy - most), min(self.m.portal.shape[0] - 1, hy + most)
        shut = np.array(self.m.portal[y0:y1 + 1, x0:x1 + 1], dtype=bool)
        ys, xs = np.mgrid[y0:y1 + 1, x0:x1 + 1]
        for cx, cy, r in self.circles:
            d = math.hypot(hx - cx, hy - cy)
            shut |= np.hypot(xs - cx, ys - cy) <= (r if d > r else d - 1.0)
        for r in self.rects:
            depth = np.minimum(np.minimum(xs - r[0], r[2] - xs), np.minimum(ys - r[1], r[3] - ys))
            ours = min(hx - r[0], r[2] - hx, hy - r[1], r[3] - hy)
            shut |= (depth >= 0) & (depth > ours)
        a = self.area
        if a is not None:
            out = (np.maximum(a[0] - xs, 0) + np.maximum(xs - a[2], 0)
                   + np.maximum(a[1] - ys, 0) + np.maximum(ys - a[3], 0))
            shut |= out > max(a[0] - hx, 0) + max(hx - a[2], 0) + max(a[1] - hy, 0) + max(hy - a[3], 0)
        rows, cols = np.nonzero(shut)
        return self.m.without({(int(x) + x0, int(y) + y0) for y, x in zip(rows, cols)} - {here})


def _walk_most(keep: float) -> int:
    return max(30, int(keep) * WALK_MOST)


def _threats(bot: Bot, snap: dict[str, Any], keep: float) -> list[keepoff.Threat]:
    return [(e["x"], e["y"], keep) for e in _all(bot, snap)]


def spot(bot: Bot, snap: dict[str, Any], mid: int | None, boss: dict[str, Any], keep: float) -> Cell | None:
    """The cell to keep our distance from: at the steps kept round the boss, with a clear shot at it
    and a way there that doesn't pass near a boss (keepoff.rings) - the one where the monster we
    fight is still in reach first, then (following) within the heals' reach of the player and then of
    the team, then the fewest other monsters near, then the shortest walk. None at that distance: the
    furthest from it within reach that gains GAIN and keeps that monster in reach. Both by a wide way
    round first, and only then by a close one. Never past a one-way door we couldn't come back
    through. None: fought from here."""
    mid_map = snap_map(snap)
    m = hazards.ground(bot, mid_map)
    me = snap["self"]
    here = keepoff.here_cell(m, me)
    most = _walk_most(keep)
    ground = _Ground(bot, m, snap)
    path = ground.path(here, most)
    threats = _threats(bot, snap, keep)

    def steps(*levels: float) -> list[Any]:
        return [ring.steps_arr(here, limit=most) for ring in keepoff.rings(path, here, threats, levels)]
    reach = bot.reach()
    bx, by = float(boss["x"]), float(boss["y"])
    r = int(math.ceil(reach))
    cells = {(x, y): math.hypot(x - bx, y - by)
             for y in range(int(by) - r, int(by) + r + 2) for x in range(int(bx) - r, int(bx) + r + 2)}
    back = m.two_way(*here) if m.gate.any() else None
    cells = {c: d for c, d in cells.items() if d <= reach and ground.may_stand(*c)
             and (back is None or c[1] * m.W + c[0] in back)}
    seen: list[dict[str, Any]] = snap.get("entities", [])
    others = [(e["x"], e["y"]) for e in seen
              if e.get("kind") == "monster" and e.get("id") != boss["id"] and 1 < (e.get("maxhp") or 0) < NPC_HP
              and (e.get("hp") or 0) > 0]
    target = next((e for e in seen if e.get("id") == mid and mid != boss["id"]), None)
    player = _followed(bot, snap)
    team = _team(bot, snap, player)
    healing = _heal_range(bot) if player is not None or team else 0.0

    def heals(c: Cell) -> tuple[float, int]:
        return _past(c, player, healing), _left_out(c, team, healing)

    def sees(c: Cell, e: dict[str, Any]) -> bool:
        return bot.clear_shot({"x": c[0], "y": c[1]}, e, mid_map)

    def off_target(c: Cell) -> bool:
        return target is not None and not (math.hypot(target["x"] - c[0], target["y"] - c[1]) <= reach
                                           and sees(c, target))

    def crowd(c: Cell) -> int:
        return sum(math.hypot(x - c[0], y - c[1]) <= CROWD for x, y in others)

    def pick(found: list[Cell], key: Callable[[Cell], tuple[Any, ...]]) -> Cell | None:
        return next((c for c in sorted(found, key=key) if sees(c, boss)), None)

    at = [(x, y) for x, y, _keep in threats]

    def nearest_boss(c: Cell) -> float:
        return min(math.hypot(x - c[0], y - c[1]) for x, y in at)

    # (never a spot that another boss would send us off from at once)
    at_steps = [c for c, d in cells.items() if keep - 1.0 <= d <= keep + EDGE and nearest_boss(c) >= keep - SLACK]
    further = [c for c in cells if nearest_boss(c) >= _far(boss, me) + GAIN]
    for levels in ((math.inf, keepoff.NEAR), (keepoff.CLOSE,)):
        fields = steps(*levels)
        for field in fields:
            def walk(c: Cell) -> int:
                return int(field[c[1] * m.W + c[0]])
            best = pick([c for c in at_steps if walk(c) >= 0],
                        lambda c: (off_target(c), *heals(c), crowd(c), walk(c), abs(cells[c] - keep)))
            if best is not None:
                return best
        for field in fields:
            def walk_far(c: Cell) -> int:
                return int(field[c[1] * m.W + c[0]])
            best = pick([c for c in further if walk_far(c) >= 0 and not off_target(c)],
                        lambda c: (-round(nearest_boss(c)), *heals(c), crowd(c), walk_far(c)))
            if best is not None:
                return best
    return None


def _way_round(bot: Bot, keep: float) -> keepoff.Planner:
    """The walk to the spot, planned round the bosses where they stand when it is planned."""
    def plan(m: MapModel, here: Cell, goal: Cell) -> MapModel:
        snap = bot.snap()
        path = _Ground(bot, m, snap).path(here, _walk_most(keep))
        for ring in keepoff.rings(path, here, _threats(bot, snap, keep)):
            if keepoff.reached(ring, ring.steps_arr(here), goal):
                return ring
        return path
    return plan


def _never() -> bool:
    """The walk's look_early round a boss: no look sooner, but looks while a stun holds us too."""
    return False


def _walk(bot: Bot, cell: Cell, mid: int | None, boss: dict[str, Any], keep: float) -> str:
    """Walk to the spot, looking after ourselves on the way: potions as on any walk, heals, shields
    and the pet's (none for a follower that only heals); the boss dead or gone ends the walk. A stun
    stops the steps only: skills are still cast. A heal of the pet or of a teammate that is due lets go
    of the keys first, as in a fight carried on while walking (its presses hold the loop until the game
    casts it), then we walk on. mid: the monster fought, None between fights."""
    boss_id = boss["id"]

    def on_the_way(_me: dict[str, Any]) -> bool:
        snap = bot.snap()
        bot.count_kills(snap)
        if not any(e.get("id") == boss_id and (e.get("hp") or 0) > 0 for e in snap["entities"]):
            return True
        if not followopts.heal_only(bot):
            pets.look_after(bot, snap)
        if not (teamheal.look_after(bot, snap) or pets.heal_in_fight(bot, snap) or bot.walk_heal):
            _press(bot, snap, mid)
        return bool(bot.walk_heal)

    was_heal, was_early = getattr(bot, "walk_heal", None), getattr(bot, "look_early", None)
    bot.look_early = _never
    walked = "stuck"
    try:
        # (only that way: never into a zone, a circle or a door to get round someone in it)
        with keepoff.around(bot, _way_round(bot, keep), only=True):
            for _stop in range(HEAL_STOPS + 1):
                bot.walk_heal = False
                walked = bot.walk_to(cell, near=on_the_way)
                if not bot.walk_heal:
                    break
                bot.walk_heal = None          # the keys are up: what waited is cast now
                pets.heal_waited(bot, bot.snap())
                if walked != "near":
                    break
    except NoWay:
        walked = "stuck"
    finally:
        bot.walk_heal, bot.look_early = was_heal, was_early
    _give_back_freed(bot)
    return walked


def _give_back_freed(bot: Bot) -> None:
    """A channel a combo freed, pressed once on the walk and not reported cast (a stun, a silence, out
    of reach): ours again, for the fight we stand in to cast (restore_channel waits for a late report)."""
    held: tuple[str, float, int | None] | None = bot.__dict__.pop("boss_range_freed", None)
    sb = bot.skillbook
    if held is None or sb is None:
        return
    name, at, me_id = held
    sb.read_casts(me_id)
    if sb.used.get(name, -math.inf) < at - REPORT_SLACK:
        sb.restore_channel(name)


def _press(bot: Bot, snap: dict[str, Any], mid: int | None) -> None:
    """One press on the way: our heals and shields; with "Attack while moving" (a dungeon: Tools,
    Dungeons' "shoot while walking"), whatever the fight would press at the monster we fight, when it is
    in reach."""
    sb = bot.skillbook
    if sb is None or not sb.ok:
        return
    me = snap["self"]
    now = bot.clock.time()
    sb.read_casts(me.get("id"))
    shoots = bot.move_shots if getattr(bot, "in_instance", False) else bot.p.get("shoot_while_walking")
    target = next((e for e in snap["entities"] if e.get("id") == mid and (e.get("hp") or 0) > 0), None)
    sb.on_the_move = True      # instant skills only: a channel breaks as we walk on
    try:
        # the emergency and the class's own shields first, as in a fight we stand in
        press: Press | str | None = sb.emergency(me, now, fighting=True) or sb.move_guard(me, now)
        if press is None:
            if (shoots and target is not None and _far(target, me) <= bot.reach()
                    and bot.clear_shot(me, target, snap_map(snap)) and bot.ui().get("target") == mid):
                press = sb.pick(snap, target)
            else:
                heal = sb.heal_now(me, now)      # ("wait": the cooldown runs, and a free press may go)
                press = (heal if isinstance(heal, tuple) else
                         (None if sb.gcd_wait(now) else sb.dispel_now(me, now)) or sb.free_press(me, now))
    finally:
        sb.on_the_move = False
    if isinstance(press, tuple):
        bot.key(_still(bot, sb, press))
        if press[1] in classplay.of(sb.cls).combo_channels:
            bot.__dict__["boss_range_freed"] = (press[1], now, me.get("id"))


def _still(bot: Bot, sb: SkillBook, press: Press) -> str:
    """The skill's stationary key when the attack keys walk us to the target."""
    if not bot.keys_walk():
        return press[0]
    up = sb.page()
    x = next((x for pg in (up, 1 - up) for x in sb.slots.get(pg, [])    # (the other: by its slot)
              if x["name"] == press[1] and x["key"] == press[0]), None)
    return (x.get("still") or press[0]) if x else press[0]


# ---------------------------------------------------------------- following a player (engine/follow)
def follow_kept(bot: Bot) -> float | None:
    """The steps to keep from a boss while following a player: as kept(), but a follower that only
    heals never attacks, so its steps aren't cut to its attack's reach, and a short one (no attack on
    a key) doesn't make it one that fights from close by: only a melee class is. None when not
    following."""
    if not bot.p.get("boss_fight_keep") or not getattr(bot, "following", None):
        return None
    if not followopts.heal_only(bot):
        return kept(bot)
    bot.reach()               # (reads the skills first: the class is known after)
    return None if _melee(bot.skillbook) else float(_chosen(bot.p))


def _engaged(bot: Bot, snap: dict[str, Any]) -> list[dict[str, Any]]:
    """The bosses the team is on while we follow: those striking us, or already hurt that we have seen
    with a clear shot - kept while they stay in view and hurt, so that stepping behind a wall for a
    heal doesn't walk us back up to one."""
    found = _all(bot, snap)
    if not found:
        return []
    hitting = bot.attackers()
    mid_map, me = snap_map(snap), snap["self"]
    seen: set[tuple[Any, int]] = bot.__dict__.setdefault("boss_range_engaged", set())
    on: list[dict[str, Any]] = []
    for e in found:
        key = (mid_map, e["id"])
        hurt = e["hp"] < (e.get("maxhp") or 0)
        if e["id"] in hitting or (hurt and (key in seen or bot.clear_shot(me, e, mid_map))):
            seen.add(key)
            on.append(e)
        elif not hurt:
            seen.discard(key)
    return on


def _team_boss(bot: Bot, snap: dict[str, Any]) -> dict[str, Any] | None:
    """The nearest boss the team is on (_engaged)."""
    return min(_engaged(bot, snap), key=lambda e: _far(e, snap["self"]), default=None)


def held_off(bot: Bot, cell: tuple[float, float], me: dict[str, Any] | None = None) -> bool:
    """Following with the box ticked, a walk to cell ends where we are: cell is within the steps kept of
    a boss the team is on, and we have come as close to that boss as we go (by_player chooses where we
    stand from there). Never for a `come`: they asked for us beside them. me: ours, when the caller
    has it."""
    if not getattr(bot, "following", None) or getattr(bot, "coming", False):
        return False
    keep = follow_kept(bot)
    if keep is None:
        return False
    snap = bot.snap()
    at = {"x": float(cell[0]), "y": float(cell[1])}
    here = snap["self"] if me is None else me
    # (SLACK past the steps kept: a walk that ran a little on is not sent back off the boss)
    return any(_far(b, here) <= keep + SLACK and _far(b, at) < keep for b in _engaged(bot, snap))


def walk_stop(bot: Bot, cell: tuple[float, float]) -> Callable[[dict[str, Any]], bool] | None:
    """The near() of a walk to cell at the end of a follow's trip from another map (held_off); None for
    any other walk."""
    if (not getattr(bot, "following", None) or getattr(bot, "coming", False)
            or not bot.p.get("boss_fight_keep")):
        return None
    return lambda me: held_off(bot, cell, me)


def _heal_range(bot: Bot) -> float:
    """How near the player we stay when a boss keeps us off: our team heal's reach, else a heal's
    usual reach (so that the team's healer reaches us)."""
    ours = None if followopts.attack_only(bot) else teamheal.heal_reach(bot)
    return ours or teamheal.REACH


def _heals(bot: Bot, snap: dict[str, Any], at: dict[str, Any], player: dict[str, Any]) -> bool:
    return _far(player, at) <= _heal_range(bot) and bot.clear_shot(at, player, snap_map(snap))


def _followed(bot: Bot, snap: dict[str, Any]) -> dict[str, Any] | None:
    """The player we follow, when in view."""
    want = str(getattr(bot, "following", None) or "").strip().lower()
    if not want:
        return None
    return next((e for e in snap.get("entities", ())
                 if e.get("kind") == "player" and str(e.get("name") or "").strip().lower() == want), None)


def _team(bot: Bot, snap: dict[str, Any], player: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The teammates in view a follower that heals keeps within reach too, after the player followed."""
    if not getattr(bot, "following", None) or followopts.attack_only(bot) or teamheal.heal_reach(bot) is None:
        return []
    theirs = None if player is None else player.get("id")
    return [e for e in teamheal.mates(bot, snap) if e.get("id") != theirs]


def _past(c: tuple[float, float], player: dict[str, Any] | None, reach: float) -> float:
    """How far beyond reach of the player the cell is (0 within it, or with no player)."""
    return 0.0 if player is None else max(0.0, math.hypot(c[0] - player["x"], c[1] - player["y"]) - reach)


def _left_out(c: tuple[float, float], team: list[dict[str, Any]], reach: float) -> int:
    """The teammates further than reach from the cell."""
    return sum(math.hypot(c[0] - e["x"], c[1] - e["y"]) > reach for e in team)


def by_player(bot: Bot, snap: dict[str, Any], player: dict[str, Any] | None, near: float) -> bool:
    """Following with the box ticked, a boss the team is on: never walked up to - not even to the
    player beside it - nor stood by closer than the steps kept, and within the reach of the heals of the
    player, then of the team, where a spot allows it (_follow_spot). True when this look was spent that
    way; False to follow as before: no such boss, or the player well away from every boss, so that
    walking up to within near of them stays clear of them all. player None: out of view."""
    keep = follow_kept(bot)
    if keep is None:
        return False
    boss = _team_boss(bot, snap)
    if boss is None or (player is not None and all(_far(b, player) >= keep + near for b in _all(bot, snap))):
        return False
    me = snap["self"]

    def find() -> Cell | None:
        return _follow_spot(bot, snap, boss, keep, player)
    if _far(boss, me) < keep - SLACK:
        if step(bot, snap, None, boss, keep, find):
            return True
        if player is None:
            return False          # nowhere better: on to look for the player, the walk going round it
    elif player is None:
        return False
    elif (not _heals(bot, snap, me, player)
          or _left_out((me["x"], me["y"]), _team(bot, snap, player), _heal_range(bot))):
        _to_the_player(bot, snap, boss, keep, player, find)
    bot.sleep(0.3)
    return True


def _better(bot: Bot, snap: dict[str, Any], cell: Cell, player: dict[str, Any]) -> bool:
    """Is cell a better place to heal from than ours: back within reach of the player or at least GAIN
    nearer to them; within it already, more of the team within reach too."""
    me = snap["self"]
    there = {"x": float(cell[0]), "y": float(cell[1])}
    if not _heals(bot, snap, me, player):
        return _heals(bot, snap, there, player) or _far(player, there) <= _far(player, me) - GAIN
    team, reach = _team(bot, snap, player), _heal_range(bot)
    return _heals(bot, snap, there, player) and _left_out(cell, team, reach) < _left_out((me["x"], me["y"]),
                                                                                         team, reach)


def _to_the_player(bot: Bot, snap: dict[str, Any], boss: dict[str, Any], keep: float, player: dict[str, Any],
                   find: Callable[[], Cell | None]) -> None:
    """Off the boss but out of the heals' reach of the player or of a teammate: to a better spot
    (_better). Its own wait between looks: a boss come close is moved off meanwhile."""
    me = snap["self"]
    if bot.clock.time() < bot.__dict__.get("boss_range_rejoin", 0.0) or me.get("speed") == 0:
        return
    cell = find()
    walked = ""
    if cell is not None and _better(bot, snap, cell, player):
        walked = _walk(bot, cell, None, boss, keep)
    bot.__dict__["boss_range_rejoin"] = bot.clock.time() + (GAP if walked not in ("", "stuck") else STAY)


def _round(at: dict[str, Any], radius: float) -> set[Cell]:
    """The cells within radius of a being."""
    x, y = float(at["x"]), float(at["y"])
    return {(cx, cy) for cy in range(int(y - radius), int(y + radius) + 2)
            for cx in range(int(x - radius), int(x + radius) + 2) if math.hypot(cx - x, cy - y) <= radius}


def _follow_spot(bot: Bot, snap: dict[str, Any], boss: dict[str, Any], keep: float,
                 player: dict[str, Any] | None) -> Cell | None:
    """A follower's spot off the boss: at least the steps kept from every boss, by a way that doesn't
    pass near one (keepoff.rings), within the heals' reach of the player where one is, then of as much
    of the team as may be (one that sees the player first), then the shortest walk; none within it,
    the one nearest the player. Cornered, the furthest from the bosses that takes us at least GAIN
    further off."""
    mid_map = snap_map(snap)
    m = hazards.ground(bot, mid_map)
    me = snap["self"]
    here = keepoff.here_cell(m, me)
    most = _walk_most(keep)
    cells = _round(boss, keep + FOLLOW_RING)
    reach = _heal_range(bot)
    if player is not None:
        most = max(most, int(_far(player, me) + keep))
        cells |= _round(player, reach)
    ground = _Ground(bot, m, snap)
    path = ground.path(here, most)
    threats = _threats(bot, snap, keep)
    back = m.two_way(*here) if m.gate.any() else None
    cells = {c for c in cells if ground.may_stand(*c) and (back is None or c[1] * m.W + c[0] in back)}
    team = _team(bot, snap, player)

    def nearest_boss(c: Cell) -> float:
        return min(math.hypot(x - c[0], y - c[1]) for x, y, _keep in threats)

    def heals(c: Cell) -> tuple[float, int]:
        return _past(c, player, reach), _left_out(c, team, reach)

    def sees(c: Cell) -> bool:
        return player is None or bot.clear_shot({"x": c[0], "y": c[1]}, player, mid_map)
    far_enough = [c for c in cells if nearest_boss(c) >= keep - 1.0]
    further = [c for c in cells if nearest_boss(c) >= _far(boss, me) + GAIN]
    for levels in ((math.inf, keepoff.NEAR), (keepoff.CLOSE,)):
        fields = [ring.steps_arr(here, limit=most) for ring in keepoff.rings(path, here, threats, levels)]
        for field in fields:
            walks = {c: int(field[c[1] * m.W + c[0]]) for c in far_enough}
            found = sorted((c for c in far_enough if walks[c] >= 0), key=lambda c: (*heals(c), walks[c]))
            if found:
                return next((c for c in found if not _past(c, player, reach) and sees(c)), found[0])
        for field in fields:
            walks = {c: int(field[c[1] * m.W + c[0]]) for c in further}
            found = sorted((c for c in further if walks[c] >= 0),
                           key=lambda c: (-round(nearest_boss(c)), *heals(c), walks[c]))
            if found:
                return found[0]
    return None


@contextlib.contextmanager
def round_bosses(bot: Bot, snap: dict[str, Any]) -> Generator[None]:
    """A follow's walks while the team is on a boss: planned round every boss (keepoff), never closer
    than the steps kept where there is a way."""
    keep = follow_kept(bot)
    if keep is None or _team_boss(bot, snap) is None:
        yield
        return

    def plan(m: MapModel, here: Cell, goal: Cell) -> MapModel:
        for ring in keepoff.rings(m, here, _threats(bot, bot.snap(), keep)):
            if keepoff.reached(ring, ring.steps_arr(here), goal):
                return ring
        return m
    with keepoff.around(bot, plan):
        yield
