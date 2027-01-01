"""The class's own skills while we walk off from a boss (classplay flight), each on a key and ready:
the Elf's Magic Shield, the Priest's Concentrated Will, the Sorceress's Undying Resolve, the
Mage's Ice Shield and the Assassin's Shadow Steps at once; the Priest's Divine Protection when
something holds us where we stand; the Assassin's Shadow Cloak once the boss strikes us or a debuff
lands; the Hunter's Escape, jumping back from a boss it selects, one no further off than the game
sends a targeted skill (combat.TARGET_REACH); and the Elf's Invisibility once well away: a potion
first if one is needed, then nothing at all until it ends, for the boss loses us.

Only on the walk off from a boss (bosses.keep_away, and the walk to the door in
bosses.leave_for_a_while), never in a fight on the way, never a skill the player set to Never (one set
to emergencies only at low HP). The Warrior and the Orc raise nothing."""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable, Generator
from typing import TYPE_CHECKING, Any

from . import beasts, bosses, classplay, combat, hazards, keepoff, poisonmap
from ..i18n import _
from .botparts.base import NPC_HP, snap_map

if TYPE_CHECKING:
    from .bot import Bot

WELL_AWAY = 20.0         # steps from the boss where we hide: past its skills' reach (15 yards)
TOO_CLOSE = keepoff.NEAR  # hidden, a boss this close: walk on
HELD_AFTER = 0.25        # seconds at speed 0 on the walk before we are taken to be held
AGAIN = 3.0              # a press the game didn't cast isn't tried again sooner
HIDE_LASTS = 10.0        # when the skill's text gives no time
HIDE_GRACE = 0.5         # a boss's cast at us this long after our press: we are seen still
GCD_WAIT = 3.0           # the longest a hide waits for the global cooldown
HIDE_MARGIN = 0.2        # ... and this much more before its press
JUMP_WAIT = 0.6          # for a jump to move us
FRESH_MS = 15000         # a debuff count older than this says nothing
STOPS = 4                # hides and jumps one walk off stops for, at most


def _never() -> bool:
    """The walk's look_early while we flee: no look sooner, but looks while something holds us too."""
    return False


class Flight:
    """One walk off from a boss (its name): what the class raises on the way."""

    def __init__(self, bot: Bot, book: combat.SkillBook, boss: str) -> None:
        self.bot, self.book, self.boss = bot, book, boss
        self.pending: tuple[str, combat.Skill] | None = None    # the hide or jump the walk stopped for
        self.held_since: float | None = None
        self.short_of_hide = False     # a hide is ready and the boss still within WELL_AWAY: walk on

    @property
    def tried(self) -> dict[str, float]:
        """Skill -> its last press on a walk off, kept on the bot: one walk off follows another."""
        return self.bot.__dict__.setdefault("flight_tried", {})

    def near(self, stop: Callable[[dict[str, Any]], bool] | None = None) -> Callable[[dict[str, Any]], bool]:
        """A walk's near(): our skills first, then the walk's own reason to stop. True too once the
        walk is to stop for a hide or a jump (act)."""
        def look(me: dict[str, Any]) -> bool:
            if getattr(self.bot, "look_early", None) is None:
                self.bot.look_early = _never      # (a fight on the way cleared it)
            if not getattr(self.bot, "in_fight", False) and self._look(me):
                return True
            return stop is not None and stop(me)
        return look

    def act(self) -> bool:
        """The hide or the jump a walk stopped for, done now that the walking keys are up. False when
        the walk stopped for something else."""
        if self.pending is None:
            return False
        kind, x = self.pending
        self.pending, self.held_since = None, None
        if kind == classplay.HIDE:
            self._hide(x)
        else:
            self._jump(x)
        return True

    # ---------------------------------------------------------------- one look of the walk
    def _look(self, me: dict[str, Any]) -> bool:
        """Press what is due, one skill a look; True to stop the walk for a hide or a jump."""
        now = self.bot.clock.time()
        held = self._held(me, now)
        self.short_of_hide = False
        if not self._may_press(me):
            return False
        self.book.read_casts(me.get("id"))       # (cooldowns, and the silent skills' sounds)
        snap = self.bot.snap()
        boss = bosses.nearest(snap)
        self.short_of_hide = (boss is not None and boss[1] < WELL_AWAY and self._may_hide() and any(
            when == classplay.HIDE and self._ready(name, me, now) is not None
            for name, when in self.book.class_play.flight))
        waiting = False
        for name, kind in self.book.class_play.flight:
            if (kind in (classplay.HIDE, classplay.JUMP) or (kind == classplay.HELD and not held)
                    or (kind == classplay.STRUCK_SHIELD and not self._struck(me, boss))):
                continue
            x = self._ready(name, me, now)
            if x is None:
                continue
            # (a shield taken as cast: sent inside the global cooldown, nothing would say it was refused)
            if not x.get("no_gcd") and (self.book.gcd_wait(now) or self.book.early_wait(x, now) > 0):
                waiting = True
                continue
            self._press(x, now)
            return False
        # (a shield waiting for the global cooldown goes before a hide or a jump)
        return not waiting and self._stop_for(me, snap, boss, now)

    def _stop_for(self, me: dict[str, Any], snap: dict[str, Any], boss: tuple[dict[str, Any], float] | None,
                  now: float) -> bool:
        """A hide once well away, or a jump back from the boss: the walk stops, act() does it."""
        if boss is None:
            return False          # (none in sight: nothing to hide or jump from)
        for name, kind in self.book.class_play.flight:
            x: combat.Skill | None = None
            if kind == classplay.HIDE and boss[1] >= WELL_AWAY and self._may_hide():
                x = self._ready(name, me, now)
            elif kind == classplay.JUMP and boss[1] <= combat.TARGET_REACH:
                x = self._ready(name, me, now)
                if x is not None and not (self._jump_clear(snap, boss[0]) and self._face(boss[0])):
                    x = None
            if x is not None:
                self.pending = (kind, x)
                return True
        return False

    def _ready(self, name: str, me: dict[str, Any], now: float) -> combat.Skill | None:
        """The skill on our keys when the player lets the bot press it now, it is ready and not still
        on us, and no press of it waits. One on both pages counts as on the page that is up."""
        book = self.book
        up = book.page()
        x = next((dict(s, page=pg) for pg in (up, 1 - up) for s in book.slots.get(pg, []) if s["name"] == name), None)
        if x is None:
            return None
        use = book.use_of(name)
        if use == "never" or (use == "emergency" and not book.low_hp(me)):
            return None
        if (not book.ready(x, now) or not book.affordable(x, now)
                or now - book.used.get(name, 0.0) < (book.duration(x) or 0.0)):
            return None
        # (a silent skill whose sound can't be heard is never seen to go: long before it is tried again)
        seen = book.confirm and (name not in book.class_play.sounds or book.silent(name))
        if now - self.tried.get(name, -math.inf) < (AGAIN if seen else combat.BUFF_RETRY):
            return None
        return x

    def _may_press(self, me: dict[str, Any]) -> bool:
        """The game takes a skill from us: alive, not in a safe zone, not on a Swift beast."""
        if getattr(self.bot, "walk_only", False) or me.get("hp", 1) <= 0:
            return False
        off: Callable[[dict[str, Any]], bool] | None = getattr(self.bot, "skills_off", None)
        if off is not None and off(me):
            return False
        return beasts.swift_ridden(self.bot) is None

    def _held(self, me: dict[str, Any], now: float) -> bool:
        """Held where we stand: the game's walking speed 0 for a moment while we walk (a stun, a root)."""
        if me.get("speed") != 0:
            self.held_since = None
            return False
        if self.held_since is None:
            self.held_since = now
        return now - self.held_since >= HELD_AFTER

    def _struck(self, me: dict[str, Any], boss: tuple[dict[str, Any], float] | None) -> bool:
        """The boss strikes us, or a debuff is on us."""
        vitals: dict[str, Any] = me.get("vitals") or {}
        if vitals.get("age_ms", 1e9) <= FRESH_MS and int(vitals.get("debuffs") or 0) > 0:
            return True
        return boss is not None and boss[0].get("id") in self.bot.attackers()

    def _press(self, x: combat.Skill, now: float) -> None:
        if self.bot.dialog().get("open"):
            return
        press = self.book.press_support(x, now)
        if press is None:
            return
        self.tried[x["name"]] = now
        self.bot.log(_("{skill} while walking off from {boss}", skill=press[1], boss=self.boss))
        self.bot.key(press[0])

    # ---------------------------------------------------------------- the jump (the Hunter's Escape)
    def _jump_clear(self, snap: dict[str, Any], boss: dict[str, Any]) -> bool:
        """The jump straight back from the boss goes over open ground: no wall, door, ledge or danger
        zone, none of the player's no-go circles, nobody where we would pass, and no other boss or
        elite it takes us nearer to."""
        bot, me = self.bot, snap["self"]
        m = hazards.ground(bot, snap_map(snap))
        entities: list[dict[str, Any]] = snap.get("entities") or []
        solid = frozenset((int(e["x"] + 0.5), int(e["y"] + 0.5)) for e in entities if e.get("id") != me.get("id")
                          and (e.get("kind") in ("npc", "player") or (e.get("maxhp") or 0) >= NPC_HP))
        land = combat.jump_landing(m, me, boss, combat.JUMP_BACK, solid=solid)
        if land is None or hazards.jumps_into_zone(bot, me, boss, combat.JUMP_BACK):
            return False
        circles = bosses.player_no_go(bot)
        ux, uy = (land[0] - me["x"]) / combat.JUMP_BACK, (land[1] - me["y"]) / combat.JUMP_BACK
        for i in range(1, int(combat.JUMP_BACK / combat.JUMP_SAMPLE) + 1):
            k = i * combat.JUMP_SAMPLE
            x, y = int(me["x"] + ux * k + 0.5), int(me["y"] + uy * k + 0.5)
            if (m.directional[y, x] or m.portal[max(0, y - 1):y + 2, max(0, x - 1):x + 2].any()
                    or not bosses.clear_of((x, y), circles)):
                return False
        others = bosses.in_sight(snap) + bosses.elites_in_sight(bot, snap)
        return all(math.hypot(land[0] - e["x"], land[1] - e["y"])
                   >= min(math.hypot(me["x"] - e["x"], me["y"] - e["y"]), keepoff.NEAR)
                   for e in others if e.get("id") != boss.get("id"))

    def _face(self, boss: dict[str, Any]) -> bool:
        """The boss is the game's target: the jump goes straight away from it. Selected by id when
        the agent can."""
        bot, tid = self.bot, boss.get("id")
        if bot.ui().get("target") == tid:
            return True
        if not getattr(bot, "agent_act", False):
            return False
        return bot.select_target(boss) and bot.ui().get("target") == tid

    def _jump(self, x: combat.Skill) -> None:
        bot, book = self.bot, self.book
        now = bot.clock.time()
        snap = bot.snap()
        me = snap["self"]
        boss = bosses.nearest(snap)
        if (boss is None or boss[1] > combat.TARGET_REACH or not self._may_press(me) or not book.ready(x, now)
                or bot.dialog().get("open") or not self._jump_clear(snap, boss[0]) or not self._face(boss[0])):
            return
        press = book.press_support(x, now)
        if press is None:
            return
        self.tried[x["name"]] = now
        bot.log(_("{skill} while walking off from {boss}", skill=press[1], boss=self.boss))
        bot.key(press[0])
        bosses.note(bot, "jump", boss[0], boss[1])
        end = bot.clock.time() + JUMP_WAIT
        while bot.clock.time() < end:
            bot.sleep(0.1)
            at = bot.me()
            if math.hypot(at["x"] - me["x"], at["y"] - me["y"]) >= combat.JUMP_BACK / 2:
                break
        book.read_casts(me.get("id"))

    # ---------------------------------------------------------------- the hide (the Elf's Invisibility)
    def _may_hide(self) -> bool:
        """Standing still a while does us no harm here: not on a poisoned map to leave, nor in a zone."""
        return not poisonmap.due_now(self.bot) and not hazards.in_danger(self.bot)

    def _hide(self, x: combat.Skill) -> None:
        """A potion first if one is needed, the skill, then nothing at all - walking or any other action
        ends it - until its time is up, or the boss comes close or casts at us."""
        bot, book, name = self.bot, self.book, x["name"]
        self.tried[name] = bot.clock.time()
        bot.look_after()              # (potions, and anything else due, before we go quiet)
        # the global cooldown of the shield just raised: known once its cast or sound is read. Nothing
        # tells whether this press is taken, so it goes a moment after the cooldown, never early
        me_id = bot.me().get("id")
        end = bot.clock.time() + GCD_WAIT
        book.read_casts(me_id)
        while book.gcd_wait(bot.clock.time()) and bot.clock.time() < end:
            bot.sleep(0.1)
            book.read_casts(me_id)
        bot.sleep(HIDE_MARGIN)
        snap = bot.snap()
        me = snap["self"]
        now = bot.clock.time()
        if self._boss_close(snap) or not self._may_press(me) or not book.ready(x, now) or bot.dialog().get("open"):
            return
        press = book.press_support(x, now)
        if press is None:
            return
        bot.key(press[0])
        started = bot.clock.time()
        # (no report nor sound of it is known: its cooldown counts from our press)
        book.used[name] = book.used[book.cd_group(x)] = started
        bot.log(_("{skill} - standing still so that {boss} loses us", skill=name, boss=self.boss), speak=True)
        boss = bosses.nearest(snap)
        if boss is not None:
            bosses.note(bot, "hide", boss[0], boss[1])
        until = started + (book.duration(x) or HIDE_LASTS)
        while bot.clock.time() < until:
            bot.sleep(0.2)
            snap = bot.snap()
            bot.count_kills(snap)
            if snap["self"].get("hp", 1) <= 0:
                return
            if self._boss_close(snap) or self._seen_since(snap, started + HIDE_GRACE):
                bot.log(_("{boss} is close again - moving on", boss=self.boss))
                return

    def _boss_close(self, snap: dict[str, Any]) -> bool:
        boss = bosses.nearest(snap)
        return boss is not None and boss[1] < TOO_CLOSE

    def _seen_since(self, snap: dict[str, Any], since: float) -> bool:
        """A boss in sight cast at us after since: it hasn't lost us. Another monster's cast doesn't end
        the hide, which is there for the boss."""
        self.book.read_casts(snap["self"].get("id"))
        swings: dict[int, list[float]] = self.book.swings
        return any((swings.get(e["id"]) or [-math.inf])[-1] > since for e in bosses.in_sight(snap))


def start(bot: Bot, boss: dict[str, Any]) -> Flight | None:
    """What the class raises while walking off from boss; None for a class with nothing to raise, a
    character that picks no skills ("smart skills" off) or whose skills can't be read."""
    if not bot.p.get("smart_skills", True):
        return None
    book: combat.SkillBook | None | bool = getattr(bot, "skillbook", False)
    if book is None:                      # (a boss met before any fight: the skills not read yet)
        book = bot.skillbook = combat.SkillBook(bot)
    if not isinstance(book, combat.SkillBook) or not book.ok or not book.class_play.flight:
        return None
    return Flight(bot, book, str(boss.get("name") or "?"))


@contextlib.contextmanager
def walking(bot: Bot, flight: Flight | None) -> Generator[None]:
    """The walks of a walk off: the fight-on-the-way walk reads flight (FarmingMixin.leave_fighting),
    no jump ahead takes the Hunter's Escape (walking._jump_ahead), and the looks go on while something
    holds us."""
    if flight is None:
        yield
        return
    was, early = bot.__dict__.get("boss_flight"), getattr(bot, "look_early", None)
    bot.__dict__["boss_flight"], bot.look_early = flight, _never
    try:
        yield
    finally:
        bot.__dict__["boss_flight"], bot.look_early = was, early
