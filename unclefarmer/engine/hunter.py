"""The Hunter's own play: his marked targets (Marked Shot, Burst Shot), the traps put down at his
feet, and Escape, his jump backward - away from a monster on top of him, out of a bad moment, ahead
on a long walk and back from a boss. His class profile (classplay) attaches Hunt to the skill book,
and the fight, the walk and the walk off from a boss only ask what is here at fixed points;
everything here is the Hunter's alone."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol

from .. import atlas, jsonio
from ..clock import clock_for
from ..i18n import _

if TYPE_CHECKING:
    from .bossflight import Flight
    from .bot import Bot
    from .combat import SkillBook
    from .combos import Skill

JUMP_BACK = 12.0         # tiles a jump backward (Escape) carries us, measured on 148 casts
JUMP_SAMPLE = 0.5        # tiles between the points of a jump's line checked for walkable ground
# Escape as a kite (Phase 1b item 6): a monster on top of a ranged character that has struck lately, HP
# under KITE_BELOW, and Escape up: jump the 12 tiles away so it spends the next seconds walking instead
# of hitting. The game jumps us away from the TARGET, whatever way we face, and only with a target
# selected (seen in game 2026-12-09: three jumps, each straight away from the monster, one of them on a
# slant). Only when the line to the landing is walkable and the target is still within reach from there.
# Under 60% HP, with a monster near, it jumps without those checks.
KITE_BELOW = 90          # % HP under which a monster on top is worth a jump
KITE_ON_TOP = 3.0        # tiles: a monster this close is on top of us
NEAR_SLACK = 0.5         # tiles past a trap's radius a monster still counts as in it: positions are a moment old
BASE_RANGE = 20.0        # the reach when no base attack on our keys gives one (Arcane Shot's)
# a jump ahead on a walk
JUMP_GAIN = 10.0         # the landing must be this far along the planned way, ...
JUMP_OFF_WAY = 1.5       # ... and within this of it
JUMP_SEEN = 0.5          # seconds a jump has to move us half its length; else the game didn't take it...
JUMP_REFUSED = 5.0       # ... and no other jump is tried on a walk for this long
JUMP_WAIT = 0.6          # for a jump back from a boss to move us


class View(Protocol):
    """What Escape sees of one pick (combat._PickView)."""

    skills: list[Skill]
    me: dict[str, Any]
    foes: list[dict[str, Any]]
    target: dict[str, Any]
    dist: float
    hp_share: float
    near_me: int             # monsters within 3 tiles of us
    now: float

    def first(self, role: str | tuple[str, ...], cond: Callable[[Skill], bool]) -> Skill | None: ...


def jump_back_skill(x: Skill) -> bool:
    """A jump backward (Escape): 12 tiles straight away from the selected target, and only with one
    selected (seen in game: jump_landing)."""
    return x.get("role") == "mobility" and "jump backward" in x.get("text", "").lower()


def is_trap(x: Skill) -> bool:
    """A skill put down at our own feet (Tar Trap and Vine Trap: seen in game)."""
    return "place a trap" in x.get("text", "").lower()


def jump_landing(model: Any, me: dict[str, Any], target: dict[str, Any], length: float = JUMP_BACK,
                 solid: frozenset[tuple[int, int]] = frozenset()) -> tuple[float, float] | None:
    """Where a jump backward lands: `length` tiles straight away from the selected target - the game
    jumps us away from it, whatever way we face (seen in game, a slant included). None when the target
    stands on our very spot (no way to tell where we would go) or a cell on the line isn't walkable
    (the map's walls, or `solid`: an NPC, a guard, a chest). On a map of one-way walls, none either
    across a side a walk couldn't cross (whether a jump does is not known)."""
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


class Hunt:
    """What the Hunter's marks, traps and Escape need from one skill book."""

    def __init__(self, book: SkillBook) -> None:
        self.book = book
        self.death_seen = 0.0    # when a target of ours was last seen dead (target_gone): its marks went with it
        self.hit_by_us: dict[int, float] = {}    # monster id -> when a cast of ours last hit it (last_death)

    # ---------------------------------------------------------------- the marked targets
    def note_hits(self, hits: list[list[int]], t: float) -> None:
        """Whom a cast of ours hit (a dodge marks nothing): their deaths take our marks (last_death)."""
        for h in hits:
            if h[1] & 7 != 2:
                self.hit_by_us[h[0]] = t
        if len(self.hit_by_us) > 200:
            self.hit_by_us = dict(sorted(self.hit_by_us.items(), key=lambda kv: kv[1])[-100:])

    def target_gone(self, now: float) -> None:
        """Our target is dead: its marks went with it."""
        self.death_seen = now

    def forget_the_map(self) -> None:
        """Another map: the ids mean other monsters here."""
        self.hit_by_us.clear()

    def last_death(self) -> float:
        """When a monster our casts had hit (and so maybe marked) was last seen dead (downed), or our
        target was gone dead (target_gone). Other deaths in sight - another player's kills on a busy
        map - take no mark of ours with them. 0 before any."""
        downed: dict[int, float] = self.book.__dict__.get("downed") or {}
        ours = max((t for mid, t in downed.items() if mid in self.hit_by_us), default=0.0)
        return max(ours, self.death_seen)

    def sure_marks(self, now: float | None = None) -> int:
        """Marked targets the game showed AFTER the last monster died, 0 otherwise. A mark sits on a
        monster and dies with it, and a reading stays fresh for POINTS_FRESH: a mark read just before
        its monster died still counted, and Burst Shot (6,000 mana, 2 minutes) went off at nothing on
        24 of a Hunter's 64 casts in a week."""
        now = now or clock_for(self.book.b).time()
        n = self.book.points(now)
        if not n or self.book.pts_at <= self.last_death():
            return 0
        return n

    def mark_shot_ready(self, now: float | None = None) -> bool:
        """A shot at the marked targets has something to hit: a sure mark, and none of them still on
        its way (it takes the marks away)."""
        from .combat import PENDING_CAST_WINDOW
        now = now if now is not None else clock_for(self.book.b).time()
        pending = self.book.pending
        return self.sure_marks(now) > 0 and not any(
            name in pending and now - pending[name] < PENDING_CAST_WINDOW for name in self.book.class_play.mark_shots
        )

    def base_range(self) -> float:
        """The reach of the base attack on our keys (Arcane Shot: 20), else BASE_RANGE."""
        ranges = [float(x["range"]) for row in getattr(self.book, "slots", {}).values() for x in row
                  if x.get("role") == "base_attack" and x.get("range")]
        return max(ranges, default=BASE_RANGE)

    def reaches_marked(self, dist: float, now: float) -> bool:
        """The fight may stay on a drifting target: it is past the base attack's reach, and a shot at
        the marked targets still reaches it."""
        book = self.book
        shots = book.class_play.mark_shots
        if not shots or dist <= self.base_range() or not self.sure_marks(now):
            return False
        up = book.page()
        return any(s["name"] in shots and book.affordable(s, now) and book.allowed(s)
                   and book.ready(s, now) and book.reaches(s, dist)
                   for pg in book.pages(up) for s in book.slots.get(pg, []))

    def far_shot(self, v: View) -> Skill | None:
        """A target past the base attack's reach that a shot at the marked targets still reaches: that
        shot instead of a walk."""
        if v.dist <= self.base_range():
            return None
        shots = self.book.class_play.mark_shots
        return v.first("aoe", lambda s: s["name"] in shots)

    # ---------------------------------------------------------------- the traps at our feet
    def strikers_within(self, radius: float) -> list[dict[str, Any]]:
        """The monsters striking at us or our pet (attackers) that stood within radius of us in the
        last pick's fresh look (SkillBook.fresh_look); none without one."""
        look = self.book.fresh_look(clock_for(self.book.b).time())
        if not look or radius <= 0:
            return []
        me = look["self"]
        hitting = self.book.b.attackers()
        return [e for e in look.get("entities", ()) if e.get("id") in hitting and e.get("hp", 0) > 0
                and math.hypot(e["x"] - me["x"], e["y"] - me["y"]) <= radius]

    def trap_in_reach(self, x: Skill) -> bool:
        """A monster striking at us stands where the trap x, put down now, would catch it."""
        return bool(self.strikers_within(float(x.get("range") or 0) + NEAR_SLACK))

    # ---------------------------------------------------------------- Escape
    def jump_ready(self, now: float) -> Skill | None:
        """A ready jump backward the player lets the bot use outside emergencies, else None. It is
        free of the global cooldown, so none is waited for."""
        book = self.book
        if not book.ok:
            return None
        cands = [dict(x, page=pg) for pg, row in book.slots.items() for x in row
                 if jump_back_skill(x) and book.allowed(x)]
        cands = [x for x in cands if book.ready(x, now) and book.affordable(x, now)]
        return cands[0] if cands else None

    def escape_choice(self, v: View) -> Skill | None:
        """The jump a pick wants now: out of a bad moment with a monster near, else as a kite."""
        choice = None
        if v.near_me and v.hp_share < 60:
            choice = v.first("mobility", lambda s: "jump backward" in s.get("text", "").lower())
        return choice or self.kite(v)

    def kite(self, v: View) -> Skill | None:
        """A jump backward away from a monster on top of us that has struck lately (KITE_BELOW):
        it walks back to us while we keep shooting. None unless the jump is sure to go away from
        it, along walkable ground, and land within reach of the target."""
        if v.hp_share >= KITE_BELOW:
            return None
        book = self.book
        jumps = [s for s in v.skills if jump_back_skill(s)]
        if not jumps or book.b.reach() < 8:
            return None
        att = set(book.swinging(v.now))
        on_top = [e for e in v.foes if e["id"] in att
                  and math.hypot(e["x"] - v.me["x"], e["y"] - v.me["y"]) <= KITE_ON_TOP]
        if not on_top:
            return None
        land = jump_landing(atlas.model(book.b.map_id()), v.me, v.target)
        if land is None:
            return None           # the target on our very spot, or a wall on the way
        ux, uy = (land[0] - v.me["x"]) / JUMP_BACK, (land[1] - v.me["y"]) / JUMP_BACK
        if any((e["x"] - v.me["x"]) * ux + (e["y"] - v.me["y"]) * uy > 0.5 for e in on_top):
            return None           # one stands where the jump would go: it would land beside it
        if math.hypot(v.target["x"] - land[0], v.target["y"] - land[1]) > book.b.reach():
            return None
        return jumps[0]

    def away_from_zones(self, me: dict[str, Any], target: dict[str, Any], skills: list[Skill],
                        wanted: list[Skill]) -> tuple[list[Skill], list[Skill]]:
        """Without the jump straight back into a danger zone."""
        from .botparts.parts import as_bot
        if any(map(jump_back_skill, (*skills, *wanted))) and jumps_into_zone(as_bot(self.book.b), me, target,
                                                                           JUMP_BACK):
            skills = [s for s in skills if not jump_back_skill(s)]
            wanted = [s for s in wanted if not jump_back_skill(s)]
        return skills, wanted


def jumps_into_zone(bot: Bot, me: dict[str, Any], target: dict[str, Any], length: float) -> bool:
    """A jump straight back from the target (Escape, length tiles) would take us over or into a danger
    zone we keep out of."""
    from . import hazards
    closed = hazards.closed_here(bot)
    if closed is None:
        return False
    x, y = float(me["x"]), float(me["y"])
    dx, dy = x - float(target["x"]), y - float(target["y"])
    d = math.hypot(dx, dy)
    if d < 0.1:
        return True           # which way it would go isn't known
    return any(closed(int(x + dx / d * k / 2 + 0.5), int(y + dy / d * k / 2 + 0.5))
               for k in range(1, int(length * 2) + 1))


# ---------------------------------------------------------------- a jump ahead on a walk
def jump_ahead(bot: Bot, hops: list[tuple[int, int]], solid: frozenset[tuple[int, int]],
               npc_cells: Callable[[tuple[int, int], dict[str, Any]], set[tuple[int, int]]],
               player_cells: Callable[[], set[tuple[int, int]]]) -> bool:
    """On a long walk on foot, outside fights: jump backward (Escape: 12 tiles, free of the global
    cooldown, every 20 s) instead of walking those tiles (Phase 1b item 6; about 0.9 s for 12 tiles
    against 2.9 s on foot). The game takes the jump only with a target selected, and jumps us straight
    away from it whatever way we face (seen in game 2026-12-09): so only with a living monster
    selected that stands so that the landing, 12 tiles away from it, lies on the planned way at least
    JUMP_GAIN steps on, the line there walkable. Turning to face away did nothing: 5,654 presses of a
    week's walks gave 424 jumps. Not while the skills are held (skills_blocked), nor on a walk off
    from a boss, where Escape jumps only back from the boss (engine/bossflight). npc_cells and
    player_cells: who stands where, as the walk sees it. True when we jumped."""
    sb = getattr(bot, "skillbook", None)
    if (sb is None or not sb.ok or bot.in_fight or bot.walk_only or not hops
            or getattr(bot, "skills_blocked", False) or bot.__dict__.get("boss_flight") is not None):
        return False
    now = bot.clock.time()
    if now < bot.__dict__.get("jump_refused_until", 0.0):
        return False
    jump = sb.jump_back_for(now)
    if jump is None:
        return False
    at = bot.me()           # (the cheap look first: most hops are too short for a jump)
    if bot.hops_length((int(at["x"]), int(at["y"])), hops) < JUMP_BACK + 3:
        return False
    snap = bot.snap()
    me = snap["self"]
    here = (float(me["x"]), float(me["y"]))
    target = _selected(bot, snap)
    if target is None:
        return False          # nothing selected: the game wouldn't jump
    npcs = npc_cells(hops[0], snap)
    landing = jump_landing(atlas.model(bot.map_id()), me, target, solid=solid | npcs)
    if landing is None or _along_way(here, hops, landing) is None:
        return False          # a wall on the line, or the jump would go off the way
    from . import beasts
    if any(r.get("active") for r in beasts.owned(bot)) or bot.dialog().get("open"):
        return False
    landing_cell = (int(landing[0] + 0.5), int(landing[1] + 0.5))
    if landing_cell in player_cells():
        return False
    press = sb.press_support(jump, now)
    if press is None:
        return False
    bot.log(_("{skill} to jump ahead", skill=press[1]))
    bot.key(press[0])
    end = bot.clock.time() + JUMP_SEEN
    while bot.clock.time() < end:
        bot.sleep(0.1)
        at = bot.me()
        if math.hypot(float(at["x"]) - here[0], float(at["y"]) - here[1]) >= JUMP_BACK / 2:
            return True
    bot.__dict__["jump_refused_until"] = bot.clock.time() + JUMP_REFUSED
    return True               # pressed: whatever happened, the walk plans again from here


def _selected(bot: Bot, snap: dict[str, Any]) -> dict[str, Any] | None:
    """The living monster the game has selected (agent `mem ui` target), in this snapshot; None
    with nothing selected, a dead or unseen one, a player or an NPC."""
    try:
        ui: object = bot.a.json("mem ui")
    except (OSError, ValueError):     # (a lost agent goes on up: the walk stops for it)
        return None
    tid: object = ui.get("target") if jsonio.is_object(ui) else None
    if not isinstance(tid, int) or tid >= 0:
        return None
    entities: list[dict[str, Any]] = snap.get("entities") or []
    e = next((x for x in entities if x.get("id") == tid), None)
    if e is None or e.get("kind") != "monster" or (e.get("hp") or 0) <= 0:
        return None
    return e


def _along_way(here: tuple[float, float], hops: list[tuple[int, int]], point: tuple[float, float]) -> float | None:
    """How far along the planned way (from here through the hops) the point lies, when it is
    within JUMP_OFF_WAY of it and at least JUMP_GAIN on; else None."""
    walked, at = 0.0, here
    best: float | None = None
    for hop in hops:
        seg = math.hypot(hop[0] - at[0], hop[1] - at[1])
        k = 0.0
        while k <= seg:
            t = k / seg if seg else 0.0
            x, y = at[0] + (hop[0] - at[0]) * t, at[1] + (hop[1] - at[1]) * t
            if math.hypot(point[0] - x, point[1] - y) <= JUMP_OFF_WAY and walked + k >= JUMP_GAIN:
                best = walked + k if best is None else max(best, walked + k)
            k += 0.5
        walked += seg
        at = (float(hop[0]), float(hop[1]))
        if walked > JUMP_BACK * 2:
            break
    return best


# ---------------------------------------------------------------- a jump back from a boss (bossflight)
def jump_clear(bot: Bot, snap: dict[str, Any], boss: dict[str, Any]) -> bool:
    """The jump straight back from the boss goes over open ground: no wall, door, ledge or danger
    zone, none of the player's no-go circles, nobody where we would pass, and no other boss or
    elite it takes us nearer to."""
    from . import bosses, hazards, keepoff
    from .botparts.base import NPC_HP, snap_map
    me = snap["self"]
    m = hazards.ground(bot, snap_map(snap))
    entities: list[dict[str, Any]] = snap.get("entities") or []
    solid = frozenset((int(e["x"] + 0.5), int(e["y"] + 0.5)) for e in entities if e.get("id") != me.get("id")
                      and (e.get("kind") in ("npc", "player") or (e.get("maxhp") or 0) >= NPC_HP))
    land = jump_landing(m, me, boss, JUMP_BACK, solid=solid)
    if land is None or jumps_into_zone(bot, me, boss, JUMP_BACK):
        return False
    circles = bosses.player_no_go(bot)
    ux, uy = (land[0] - me["x"]) / JUMP_BACK, (land[1] - me["y"]) / JUMP_BACK
    for i in range(1, int(JUMP_BACK / JUMP_SAMPLE) + 1):
        k = i * JUMP_SAMPLE
        x, y = int(me["x"] + ux * k + 0.5), int(me["y"] + uy * k + 0.5)
        if (m.directional[y, x] or m.portal[max(0, y - 1):y + 2, max(0, x - 1):x + 2].any()
                or not bosses.clear_of((x, y), circles)):
            return False
    others = bosses.in_sight(snap) + bosses.elites_in_sight(bot, snap)
    return all(math.hypot(land[0] - e["x"], land[1] - e["y"])
               >= min(math.hypot(me["x"] - e["x"], me["y"] - e["y"]), keepoff.NEAR)
               for e in others if e.get("id") != boss.get("id"))


def face(bot: Bot, boss: dict[str, Any]) -> bool:
    """The boss is the game's target: the jump goes straight away from it. Selected by id when
    the agent can."""
    tid = boss.get("id")
    if bot.ui().get("target") == tid:
        return True
    if not getattr(bot, "agent_act", False):
        return False
    return bot.select_target(boss) and bot.ui().get("target") == tid


def jump_from_boss(flight: Flight, x: Skill) -> None:
    """The jump a walk off from a boss stopped for, now that the walking keys are up."""
    from . import bosses, combat
    bot, book = flight.bot, flight.book
    now = bot.clock.time()
    snap = bot.snap()
    me = snap["self"]
    boss = bosses.nearest(snap)
    if (boss is None or boss[1] > combat.TARGET_REACH or not flight.may_press(me) or not book.ready(x, now)
            or bot.dialog().get("open") or not jump_clear(bot, snap, boss[0]) or not face(bot, boss[0])):
        return
    press = book.press_support(x, now)
    if press is None:
        return
    flight.tried[x["name"]] = now
    bot.log(_("{skill} while walking off from {boss}", skill=press[1], boss=flight.boss))
    bot.key(press[0])
    bosses.note(bot, "jump", boss[0], boss[1])
    end = bot.clock.time() + JUMP_WAIT
    while bot.clock.time() < end:
        bot.sleep(0.1)
        at = bot.me()
        if math.hypot(at["x"] - me["x"], at["y"] - me["y"]) >= JUMP_BACK / 2:
            break
    book.read_casts(me.get("id"))
