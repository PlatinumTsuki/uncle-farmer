"""Pressing, holding and letting go of keys (all through the agent, the game's own key handler).

Part of the Bot class (engine/bot.py), which puts these mixins together; methods call each other
through self whatever part they live in.
"""

from __future__ import annotations

from typing import Any

from ...clock import clock_for
from ...i18n import _
from .. import combat
from .base import (Stopped, agent_strike)
from ...link import GameLink
from .parts import Parts, as_bot


# The attack keys' modifiers (config/input.ini: W_SUSTAIN_ATTACKn = ALT+W_ATTACKn, W_LOCK_ATTACKn =
# LCTRL+W_ATTACKn) as the words of agent 45's `slot`; Shift (W_SELF_ATTACKn) stays a key press.
SLOT_MODS = {"": "", "alt": " sustain", "lctrl": " lock"}
# The mark of a second-page key pressed as its own slot (combat.PAGE_TWO), as a word of a key line.
PAGE_TWO_MOD = combat.PAGE_TWO.rstrip("+")
# The game's attack key handler (game.i.a(IZZ)) drops a press that comes within 80 ms (plus up to
# 10 more) of a press on a DIFFERENT attack key, sending only its fast-switch report (OUT op=17),
# and the dropped press becomes the one the next is measured from. Keys switched faster than that
# cast nothing at all: live in a dungeon, 65 presses in 4.7 s and not one cast. Pressing the same
# key again is never dropped, so only a switch waits. Under 120 ms the press counts, but the game
# still reports it to the server: the wait is longer than that by what the way to the game and its
# own timer may take off it.
SWITCH_GAP = 0.15
PAGE_TURN = "page"     # last_attack after Caps Lock: every key is on another slot now


def keyboard_key(bot: Any, k: str) -> str | None:
    """Key k as the keyboard takes it. A second-page key marked for its slot (combat.PAGE_TWO) that the
    slot command didn't press has page 2 turned up and loses its mark; None when the page won't turn:
    the plain key would cast what page 1 holds on it."""
    if combat.PAGE_TWO not in k:
        return k
    book: combat.SkillBook = getattr(bot, "skillbook", None) or combat.SkillBook(bot, quiet=True)
    if not (book.page() == 1 or book.flip_to(1)):
        return None
    # With page 2 up the plain key is the game's slot 11-20, the one the mark names (the game compares
    # slots, not keys: game.i.a(IZZ)). So the wait is the marked key's: only a page just turned waits
    # here. Counted as another key, every later press waited the switch gap twice over.
    bot.switch_wait(k)
    return k.replace(combat.PAGE_TWO, "")


def game_attack_keys(bot: Any) -> list[str]:
    """The game's ten attack keys (input.ini), read once and kept on the bot (_attack_keys). The
    fast-switch wait needs them as much as the slot command does: with skills by keys (agent_slots
    off) it still has to know every attack key of the game, not only the ones the profile lists."""
    keys: list[str] | None = getattr(bot, "_attack_keys", None)
    if keys is None:
        from ... import gamekeys
        keys = [str(x).lower() for x in gamekeys.attack_key_list()]
        bot._attack_keys = keys
    return keys


class KeysMixin(Parts):
    held: set[str]
    agent_keys: bool = False
    agent_slots: bool = False
    agent_page_slots: bool = False      # ... and slots 11-20 for the second page (agent 92)
    last_attack: tuple[str, float] | None = None   # (attack key as the game counts it, when pressed)

    @property
    def _link(self) -> GameLink:
        return self.a

    def attack_slot(self, k: str) -> str | None:
        """Attack key k as the game's handler tells presses apart ("j"; Alt and Left Ctrl press the
        same slot, Shift is the self-attack path, a second-page slot is another one), or None when k
        is no attack key."""
        mods, _plus, base = k.lower().rpartition("+")
        mine: list[str] = self.p.get("attack_keys") or []
        keys = [str(x).lower() for x in mine] + game_attack_keys(self)
        if base not in keys:
            return None
        words = mods.split("+")
        return ("shift+" if "shift" in words else "") + (combat.PAGE_TWO if PAGE_TWO_MOD in words else "") + base

    def switch_wait(self, k: str) -> None:
        """Before pressing attack key k: when the last attack press was on another key (or the page
        turned since), wait out SWITCH_GAP from it, so the game doesn't drop this press."""
        slot = self.attack_slot(k)
        if slot is None:
            return
        last = self.last_attack
        if last is not None and last[0] != slot:
            wait = last[1] + SWITCH_GAP - self.clock.time()
            if wait > 0:
                self.sleep(wait)
        self.last_attack = (slot, self.clock.time())

    def note_page_turn(self) -> None:
        """Caps Lock turned the skill page: the next attack press is on another slot."""
        self.last_attack = (PAGE_TURN, self.clock.time())

    def key(self, k: str, ms: int = 60) -> None:
        self.check()
        if self.press_slot(k):
            return
        plain = keyboard_key(self, k)
        if plain is not None:
            self.tap_key(plain, ms)

    def tap_key(self, k: str, ms: int = 60) -> None:
        """Use the game's keyboard handler when a key must keep its configured modifiers."""
        self.wait_keys_free()
        r = self._link.send("key %s %d" % (k, ms))
        if not r.startswith("tapped"):
            raise Stopped(_("key {key} didn't work: {why}", key=k, why=r), final=True)

    def slot_command(self, k: str) -> str | None:
        """Agent 45's `slot` line for attack key k ("j", "alt+j", "lctrl+j"), or None when k is
        no attack key: what the game's attack key would do, on the page that is up (a second-page key
        marked combat.PAGE_TWO: on the second page, as its slot 11-20), done through the game's own
        key method - no keyboard, so nothing the player holds can change it.
        The client times it as it does a key: switch_wait comes first."""
        if not self.agent_slots:
            return None
        *words, base = k.lower().split("+")
        mods = "+".join(w for w in words if w != PAGE_TWO_MOD)
        if mods not in SLOT_MODS:
            return None
        keys = game_attack_keys(self)
        if base not in keys:
            return None
        n = keys.index(base) + 1 + (len(keys) if PAGE_TWO_MOD in words else 0)
        return "slot %d%s" % (n, SLOT_MODS[mods])

    def press_slot(self, k: str) -> bool:
        """Press attack key k as a slot (True), or leave it to the keys (False). An agent that
        can't (AGENT_PATIENCE wrong answers in a row) goes back to keys for the rest of the run,
        and says so once. Either way a switch from another attack key waits first (switch_wait)."""
        self.switch_wait(k)
        line = self.slot_command(k)
        if line is None:
            return False
        r = self._link.send(line)
        if r.startswith("pressed"):
            agent_strike(self, "slot", True)
            return True
        if agent_strike(self, "slot", False):
            self.agent_slots = False
            self.log(_("skills go by keys again: {why}", why=r))
        return False

    def page_two_key(self, k: str, ms: int = 60) -> bool:
        """A script's `key page2+j`: that skill key of the second page, the page that was up left as
        it was. Its slot when the agent takes 11-20 (agent 92); else the page is turned to 2, the key
        pressed and the page turned back, also when Stop or an error cuts in. False, with nothing
        pressed, when the page won't turn."""
        self.check()
        if self.agent_page_slots and self.press_slot(k):
            return True
        # (one book for both turns: each keeps the page it last read for a moment)
        book: combat.SkillBook = getattr(self, "skillbook", None) or combat.SkillBook(as_bot(self), quiet=True)
        up = book.page()
        try:
            if not (up == 1 or book.flip_to(1)):
                return False
            self.switch_wait(k)
            self.tap_key(k.replace(combat.PAGE_TWO, ""), ms)
        finally:
            if up != 1:
                self._turn_page_back(book, up)
        return True

    def _turn_page_back(self, book: combat.SkillBook, up: int) -> None:
        """The page a `key page2+` turned away from, up again. Its waits are not the bot's: Stop and
        the daily stop would cut them short and leave page 2 up, where the plain attack keys of the
        run's ending would press other skills."""
        pause = clock_for(self).sleep
        pause(0.15)              # a press made just now shows first
        book.forget_page()
        if book.page() != up and not book.flip_to(up, pause):
            self.log(_("couldn't turn the skill page back: page 2 may still be up"), speak=True)

    def hold(self, k: str) -> None:
        self.wait_keys_free()
        r = self._link.send("keydown " + k)
        if not r.startswith("down"):
            raise Stopped(_("key {key} didn't work: {why}", key=k, why=r), final=True)
        self.held.add(k)

    def let_go(self, k: str | None = None) -> None:
        """Let go of this bot's own keys only. Another controller in the same game (the
        private-message helper, a second run) keeps walking: an older agent's `keysup` releases
        every key in the game, so there it is one `keyup` per key this bot holds."""
        if k:
            self._link.send("keyup " + k)
            self.held.discard(k)
            return
        if self.agent_keys:
            self._link.send("keysup")
        else:
            for name in sorted(self.held):
                self._link.send("keyup " + name)
        self.held.clear()

    def move_key(self, direction: str) -> str:
        move_keys: dict[str, str] = self.p["move_keys"]
        return move_keys[direction]
