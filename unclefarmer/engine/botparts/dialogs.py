"""NPCs and the game's menus: reading and choosing entries, finding and talking to NPCs, popups.

Part of the Bot class (engine/bot.py), which puts these mixins together; methods call each other
through self whatever part they live in.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

from ... import applog, jsonio as json, knowledge, settings, travel
from ...atlaslib import MapModel, cell_on, crosses_wall
from ...i18n import _
from .. import hazards, menus, npccheck, team
from .base import (Stopped, is_respawn_menu, note_failure, snap_map, steps)
from ...link import GameLink
from .parts import as_bot, Parts


NPC_REACH = 5.0       # within this of an NPC we are next to it: further, a walk up to it ended short
CLOSE_PRESSES = 6     # presses of the close key close_dialogs gives an open window
MENU_WAIT = 1.0       # seconds a menu is given before a choice, with the profile's menu_keys_retry
MENU_RESPONSE_WAIT = 0.4
MENU_PLACEHOLDER_WAIT = 3.0
MENU_CURSOR_WAIT = 0.75
MENU_STATE_POLL = 0.025
MENU_REREADS = 2      # times choose reads a menu again after the agent said it changed since the reading


def in_npc_talking_range(me: dict[str, Any], npc: dict[str, Any], model: MapModel) -> bool:
    if math.hypot(me["x"] - npc["x"], me["y"] - npc["y"]) > 3.5:
        return False
    line = list(model.line(cell_on(model, me["x"], me["y"]), (int(round(npc["x"])), int(round(npc["y"])))))
    # (the NPC's own cell may be a wall)
    return all(model.ok(x, y) for x, y in line[:-1]) and not crosses_wall(model, line[:-1])


class DialogsMixin(Parts):
    NPC_SPOT = 10.0       # an NPC sought at a known spot is the one of that name this close to it
    TRANSIENT: tuple[str, ...]
    last_popup_check: float
    talk_problem: str | None
    modes_done: bool
    trouble_heard: set[str] | None = None     # what say_trouble said aloud, while a caller keeps it (chests.py)
    # set by a caller that may talk while something hits us (chests.py): run before each ask and while the
    # menu is waited for (False: give up), and under attack the menu is asked once
    talk_tend: Callable[[], bool] | None = None

    @property
    def _game(self) -> GameLink:
        return self.a

    def say_trouble(self, line: str) -> None:
        """Why talk() or choose() got nowhere, aloud: every time, but once only while a caller that
        tries the same thing again and again keeps trouble_heard (the log has every one)."""
        heard = self.trouble_heard
        self.log(line, speak=heard is None or line not in heard)
        if heard is not None:
            heard.add(line)

    @contextmanager
    def _on_the_way(self) -> Generator[None]:
        """A walk to an NPC: what goes wrong during it (a repair's menu, say) is not this talk's
        trouble, so it is said as ever (say_trouble)."""
        heard, self.trouble_heard = self.trouble_heard, None
        try:
            yield
        finally:
            self.trouble_heard = heard

    def clear_popups(self, force: bool = False) -> bool:
        """A window the bot didn't open - a team or trade invite, a notice - turns the walking keys
        into its cursor keys, so the character stops dead (in testing, "<name> invites you to join
        the team" ended a run as six stucks in a row). Close it with Escape; an invite is
        declined. Only called where no dialog of ours can be open: walking and fighting. With
        the player's close_popups off they are left to them - but on the way out of a danger zone
        with no hearthstone to use past them, they are closed all the same."""
        kept = not self.p.get("close_popups", True)
        if kept and not hazards.leaving(self):
            return False
        now = self.clock.time()
        if not force and now - self.last_popup_check < 2.0:
            return False
        self.last_popup_check = now
        d = self.dialog()
        if not d.get("open"):
            return False
        if kept and hazards.stone_past_windows(as_bot(self)):
            return False  # the hearthstone takes us out, and the window stays for the player
        from .. import repair
        if repair.owns_question(as_bot(self), d):
            return False  # look_after will resume the pending repair, not press Escape
        top: dict[str, Any] = d.get("top") or {}
        if is_respawn_menu(self, top):
            return False  # the death handling answers it (Escape doesn't close it anyway)
        rows: list[list[dict[str, Any] | None]] = top.get("rows", [])
        texts = [t for row in rows for e in row if e for t in self.entry_texts(e)[:1]]
        inv = team.invite_in(texts)
        # (the Private messages window's box "Accept their team invites": with it unticked a trusted
        # player's invite is closed like any other window)
        if inv and settings.load_app().get("pm_accept_invites", True) and self.trusted.has(inv[0], link=self.a):
            self.note_dialog(d, "team invite from a trusted player")
            if team.accept_invite(as_bot(self)):
                self.log(_("joined {who}'s team ({team}): {who} is trusted", who=inv[0], team=inv[1]), speak=True)
                return True
        self.note_dialog(d, "popup closed")
        self.log(_("closed a window the game opened: {what}", what=(texts[0] if texts else "?")[:90]),
                 speak=kept)      # (said aloud when the player meant to keep it)
        if self.close_dialogs() and d.get("open", 1) > 1:
            repair.forget_question(as_bot(self))     # our toolbox question may have been under it
        return True

    def dialog(self) -> dict[str, Any]:
        """The open dialog. Reads while the game is mid-change ("busy: ...") are retried: the game
        shows and closes these windows on its own, so a single busy answer is not a fatal error."""
        end = self.clock.time() + 5.0
        while True:
            d = self._game.json("dialog")
            if d.get("ok"):
                return d
            why = d.get("error", "?")
            transient = getattr(self, "TRANSIENT", ())
            if not str(why).startswith(transient) or self.clock.time() > end:
                raise Stopped(_("the game's dialogs can't be read ({why}) - restart the game so the new agent loads",
                                why=why))
            self.sleep(0.25)

    def note_dialog(self, d: dict[str, Any], why: str, on_map: int | None = None) -> None:
        """Every dialog the bot meets goes to logs/dialogs.log: that's how menus get learned. on_map: the
        map it was on, for a caller that mustn't wait for the game to say it (its connection is lost)."""
        top = d.get("top")
        if not top:
            return
        map_id = self.map_id() if on_map is None else on_map      # a lost agent must surface, not look like a write failure
        lines = ["%s  %s  map %s  %s  row %s col %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                                         getattr(self, "character", "") or "?",
                                                         map_id, why, top["row"], top["col"])]
        for r, row in enumerate(top["rows"]):
            for c, e in enumerate(row):
                if e:
                    lines.append("    [%d,%d] %s\n" % (r, c, json.dumps(e, ensure_ascii=False)))
        problem = applog.dialog("".join(lines))
        if problem is not None:
            note_failure(self, "writing logs/dialogs.log", problem)

    @staticmethod
    def entry_texts(e: dict[str, Any]) -> list[str]:
        out = [e.get("text"), e.get("raw")] + [e.get(k) for k in ("f", "g", "h", "i")]
        return [t for t in out + list(e.get("options") or []) if t]

    def find_entry(self, top: dict[str, Any] | None, pattern: str, nth: int = 0) -> tuple[int, int] | None:
        """nth: pass over that many matching entries, for entries worded alike."""
        if not top:
            return None
        for r, row in enumerate(top["rows"]):
            for c, e in enumerate(row):
                if e and any(travel.matches(pattern, t) for t in self.entry_texts(e)):
                    if not nth:
                        return r, c
                    nth -= 1
        return None

    def wait_dialog(self, seconds: float = 3.0, want_open: bool = True) -> dict[str, Any] | None:
        end = self.clock.time() + seconds
        while self.clock.time() < end:
            d = self.dialog()
            if want_open and d["open"] > 0 and menus.has_entries(d.get("top") or {}):
                return d
            if not want_open and d["open"] == 0:
                return d
            self.sleep(0.15)
        return None

    def _tended_dialog(self, tend: Callable[[], bool]) -> dict[str, Any] | None:
        """wait_dialog for talk_tend's caller: `tend` run between short looks, None once it says to
        give up."""
        end = self.clock.time() + 3.0
        while self.clock.time() < end:
            d = self.wait_dialog(0.15)
            if d or not tend():
                return d
        return None

    def wait_menu_change(self, before: dict[str, Any] | None, seconds: float = MENU_RESPONSE_WAIT,
                         depth: int = 1, *, accept_input: bool = False) -> dict[str, Any]:
        """After a choice in the menu `before` (one of `depth` open menus): wait until the game
        has put up what comes next - a new menu or a text box - or the full pause has passed.

        A closed menu is not a reason to stop waiting: the game closes the menu itself the moment
        an entry is chosen, and the server's answer ("are you sure?", the next page) comes a
        moment later. Callers read the screen straight after a choice, so returning on the close
        would have them miss that answer. For the same reason the menu underneath, shown again
        when the chosen one closes, is not taken for the answer either."""
        end = self.clock.time() + seconds
        while True:
            dialog = self.dialog()
            top: dict[str, Any] = dialog.get("top") or {}
            if menus.successor(before or {}, top, int(dialog.get("open") or 0), depth):
                return dialog
            if accept_input:
                input_state = self.a.json("input")
                if input_state.get("ok") and input_state.get("open"):
                    return dialog
            remaining = end - self.clock.time()
            if remaining <= 0:
                return dialog
            self.sleep(min(MENU_STATE_POLL, remaining))

    def close_dialogs(self) -> bool:
        """Escape until no dialog is open: six presses at most. False (and a line in the log) when
        one is still there - the respawn menu, which Escape doesn't close, or a window that comes
        back. Callers that went on regardless can ask."""
        for _i in range(CLOSE_PRESSES):
            if self.dialog()["open"] == 0:
                return True
            self.key(self.p.get("esc_key", "esc"))
            self.sleep(0.3)
        if self.dialog()["open"] == 0:
            return True
        self.log(_("a window stayed open after {n} presses of the close key", n=CLOSE_PRESSES))
        return False

    def find_in_row(self, top: dict[str, Any] | None, row: str, pattern: str) -> tuple[int, int] | None:
        """The entry matching pattern in the row whose first entry matches row (a member list: one
        row per player, their name first and what can be done to them beside it)."""
        if not top:
            return None
        rows: list[list[dict[str, Any] | None]] = top["rows"]
        for r, cells in enumerate(rows):
            first = cells[0] if cells else None
            if not first or not any(travel.matches(row, t) for t in self.entry_texts(first)):
                continue
            for c, e in enumerate(cells):
                if not (c and e):
                    continue
                options: list[str] = e.get("options") or []
                if any(travel.matches(pattern, t) for t in options):
                    return r, c
        return None

    def choose(self, pattern: str, row: str | None = None, keys: bool = False,
               still: Callable[[], bool] | None = None, nth: int = 0) -> dict[str, Any] | None:
        """Pick the entry matching pattern in the open dialog, then Enter. row: only in the row
        whose first entry matches it (find_in_row). Returns the entry, or None if nothing was
        chosen - and then the reason is in the log (spoken when it is one the player can act on).
        A menu that was ours and is still up is closed again; one that is not the menu read (a text
        box, a replacement menu) is left alone.

        The entry is found in one reading of the menu. With agent 55 it is chosen right there
        (menus.choose_at: its row and column, checked against that reading); if the agent says
        the menu changed since then, the menu is read again, a few times at most - when it is the
        same step of the NPC's talk, not the next one (another step is another choice). Else the
        walking keys move the cursor to it - a row the shorter way round, as the game's rows wrap
        (menus.row_keys) - and Enter chooses it. keys: the keys way even with agent 55, for the
        second try of a choice whose result is checked (a chest that stays, a ride or a dungeon
        that doesn't take us): on one player's computer the direct choice was made and the game
        did nothing, again and again.

        With the character's menu_keys_retry ticked, the menu is given MENU_WAIT first: that
        player's menus work by hand, a second or more after they open, and the bot chose in the
        same instant.

        still: asked just before choosing, after that wait; False (what the menu is about is gone):
        nothing is chosen, and the caller says why.

        nth (without row): the entry after nth matching ones, where several are worded alike."""
        if self.p.get("menu_keys_retry", False):
            self.sleep(MENU_WAIT)
        if still is not None and not still():
            return None
        reading = 0
        while True:
            reading += 1
            seen = self._entry_in_menu(pattern, row, nth)
            if seen is None:
                return None
            d, top, where = seen
            self.note_dialog(d, "choosing /%s/" % pattern if row is None else "choosing /%s/ in /%s/" % (pattern, row))
            if pattern != team.ACCEPT and team.invite_in([t for r_ in top["rows"] for e_ in r_ if e_ for t in self.entry_texts(e_)]):
                # a stranger's invitation came up over the menu: "yes" in it is not the "yes" the caller
                # means (a confirmation of its own). Declined, as clear_popups does; the caller sees no entry.
                self.log(_("a team invite came up over the menu - declined, nothing chosen"), speak=True)
                self.close_dialogs()
                return None
            if where is None:
                self.say_trouble(_("the menu has no entry like \"{want}\"", want=menus.readable(pattern)))
                self.close_dialogs()
                return None
            r, c = where
            entry = top["rows"][r][c]
            name = (entry.get("options") or [None])[0] or entry.get("text") or entry.get("raw")
            depth = max(1, int(d.get("open") or 0))
            if keys:
                break
            if menus.choose_at(as_bot(self), top, r, c):
                self.log(_("choosing \"{entry}\"", entry=name))
                after = self.wait_menu_change(top, depth=depth, accept_input=True)
                self._note_unmoved(top, after, name)
                return entry
            now: dict[str, Any] = self.dialog().get("top") or {}
            if not (now and menus.has_entries(now) and not menus.same_menu(top, now)
                    and menus.same_step(top, now)) or reading > MENU_REREADS:
                break         # the agent can't choose directly, the menu keeps changing, or it is another step: the keys
            # the menu was sent again between the reading and the choice: nothing was chosen, read it again
        return self._choose_with_keys(top, r, c, depth, name, entry)

    def _entry_in_menu(self, pattern: str, row: str | None,
                       nth: int = 0) -> tuple[dict[str, Any], dict[str, Any], tuple[int, int] | None] | None:
        """The open dialog, its top menu and where the entry is in it (None for "not in it"), waiting
        briefly for it to fill: a menu opened a moment ago may still be empty or
        partly there. None when there is nothing to choose in: a text box is open, no menu is open, or
        another menu took the place of the one being waited on."""
        input_state = self.a.json("input")
        if input_state.get("ok") and input_state.get("open"):
            self.say_trouble(_("a text box is open, so nothing can be chosen in the menu"))
            return None
        d = self.dialog()
        top = d.get("top")
        if not top:
            self.log(_("no menu is open, nothing to choose"))
            return None
        instance = top.get("instance")
        wait = MENU_RESPONSE_WAIT if menus.has_entries(top) else MENU_PLACEHOLDER_WAIT
        end = self.clock.time() + wait
        while True:
            if row is not None:
                where = self.find_in_row(top, row, pattern)
            else:
                where = self.find_entry(top, pattern, nth) if nth else self.find_entry(top, pattern)
            remaining = end - self.clock.time()
            if where is not None or instance is None or remaining <= 0:
                return d, top, where
            self.sleep(min(MENU_STATE_POLL, remaining))
            before = top
            d = self.dialog()
            top = d.get("top")
            if not top:
                self.say_trouble(_("the menu closed while waiting for \"{want}\" - nothing chosen", want=menus.readable(pattern)))
                return None
            if top.get("instance") != instance:
                if menus.has_entries(before):
                    self.say_trouble(_("the menu changed while waiting for \"{want}\" - nothing chosen", want=menus.readable(pattern)))
                    return None
                instance = top.get("instance")      # a menu that was still empty, replaced by the real one

    def _choose_with_keys(self, top: dict[str, Any], r: int, c: int, depth: int, name: Any,
                          entry: dict[str, Any]) -> dict[str, Any] | None:
        """Move the cursor to row r, column c of the menu read as `top` and press Enter - when it is
        still that menu, with the cursor on that entry. Else nothing is chosen, and it is said."""
        if self._move_to(top, r, c) is None:
            self.say_trouble(_("couldn't move to the menu entry"))
            self._close_if_ours(top, depth)
            return None
        input_state = self.a.json("input")
        current = self.dialog()
        ready: dict[str, Any] = current.get("top") or {}
        box = bool(input_state.get("ok") and input_state.get("open"))
        same = current.get("open") == depth and menus.same_menu(top, ready)
        if box or not same or (ready.get("row"), ready.get("col")) != (r, c):
            self.say_trouble(_("the menu changed while moving to \"{entry}\" - nothing chosen", entry=name))
            if same and not box:
                self.close_dialogs()
            return None
        self.log(_("choosing \"{entry}\"", entry=name))
        self.key(self.p.get("enter_key", "enter"))
        self.wait_menu_change(top, depth=depth, accept_input=True)
        return entry

    def _close_if_ours(self, top: dict[str, Any], depth: int) -> None:
        """Close the menu a failed choice leaves up, when it is the one read as `top`: not a text box
        over it, not another menu that came up meanwhile."""
        box = self.a.json("input")
        current = self.dialog()
        if box.get("ok") and box.get("open"):
            return
        if current.get("open") == depth and menus.same_menu(top, current.get("top") or {}):
            self.close_dialogs()

    def _note_unmoved(self, top: dict[str, Any], after: dict[str, Any], name: Any) -> None:
        """The game closes a menu the moment an entry is chosen. The same menu still up after a
        direct choice means the game didn't act on it: said in the log and noted in dialogs.log
        with the agent's answer (agent 78: what the game's Enter returned, who was selected)."""
        now: dict[str, Any] = after.get("top") or {}
        if not now or not menus.same_menu(top, now):
            return
        box = self.a.json("input")
        if box.get("ok") and box.get("open"):
            return                     # a quantity box over the menu: the choice was taken
        answer = str(self.__dict__.get("last_choice") or "")
        self.note_dialog(after, "still open after choosing (%s)" % answer)
        self.log(_("the game left the menu open after \"{entry}\" ({answer})", entry=name, answer=answer))

    def cursor_to(self, top: dict[str, Any], r: int, c: int) -> dict[str, Any] | None:
        """Put the menu's cursor on row r, column c without choosing it (a key that acts on the
        entry under the cursor comes next: the info key on a team member). The menu as it
        stands, or None if the cursor didn't get there."""
        return self._move_to(top, r, c)

    def _wait_menu_cursor(self, menu: dict[str, Any], axis: str, position: int) -> dict[str, Any] | None:
        end = self.clock.time() + MENU_CURSOR_WAIT
        while True:
            current: dict[str, Any] = self.dialog().get("top") or {}
            if not menus.same_menu(menu, current):
                return None
            remaining = end - self.clock.time()
            if current[axis] != position or remaining <= 0:
                return current
            self.sleep(min(MENU_STATE_POLL, remaining))

    def _move_to(self, top: dict[str, Any], r: int, c: int) -> dict[str, Any] | None:
        """Move the menu's cursor to row r, column c with the walking keys: the row first, the
        shorter way round (the game's rows wrap), then the column (they don't wrap; Left/Right
        step through an entry's options on the way). A press that doesn't move the cursor means a
        list that doesn't wrap: straight there from then on. Not sure which way a key moves it: a
        press that moves it the other way swaps the two keys, once. The menu as it stands at the
        end, or None if the cursor didn't get there."""
        mk = self.p["move_keys"]
        current: dict[str, Any] | None = self.dialog().get("top")
        if current is None or not menus.same_menu(top, current):
            return None
        top = current
        rows = len(top["rows"])
        step = {mk["down"]: 1, mk["up"]: -1}
        wraps, swapped = True, False
        for _press in range(rows * 2 + 6):
            if top["row"] == r:
                break
            way = menus.row_keys(top["row"], r, rows)[0] if wraps else (1 if r > top["row"] else -1)
            key = next(k for k, s in step.items() if s == way)
            before = top["row"]
            self.key(key)
            current = self._wait_menu_cursor(top, "row", before)
            if current is None:
                return None        # the menu closed on its own: no more presses, they would walk the character
            top = current
            moved = (top["row"] - before) % rows
            went = 1 if moved == 1 else -1 if moved == rows - 1 else 0
            if went == way or (rows == 2 and moved == 1):
                continue
            if went == 0:
                wraps = False
            elif not swapped:
                step = {k: -s for k, s in step.items()}
                swapped = True
        if top["row"] != r:
            return None
        flips = 0
        key = mk["left"] if top["col"] > c else mk["right"]
        for _press in range(rows * 2 + 6):
            if top["col"] == c:
                break
            before = top["col"]
            self.key(key)
            current = self._wait_menu_cursor(top, "col", before)
            if current is None:
                return None        # as above
            top = current
            if abs(top["col"] - c) > abs(before - c) and flips == 0:
                key, flips = (mk["right"] if key == mk["left"] else mk["left"]), 1
        return top if top["row"] == r and top["col"] == c else None

    def find_npc(self, name: str, near: tuple[float, float] | None = None, within: float | None = None) -> dict[str, Any] | None:
        """The NPC with that name the game knows about, the one nearest `near` (or us). within:
        only one that close to near - two NPCs share a name (a city's two airship administrators
        fly to different cities), and the one in sight is not the one at the spot we want."""
        snap = self.snap()
        if npccheck.blind() and npccheck.in_data(int(snap_map(snap) or 0), name):
            return npccheck.without_name(as_bot(self), snap, name, near)
        me = snap["self"]
        x0, y0 = near if near else (me["x"], me["y"])
        hits = [e for e in snap["entities"] if (e.get("name") or "").strip().lower() == name.strip().lower()]
        if near and within is not None:
            hits = [e for e in hits if math.hypot(e["x"] - x0, e["y"] - y0) <= within]
        hits.sort(key=lambda e: math.hypot(e["x"] - x0, e["y"] - y0))
        return hits[0] if hits else None

    def look_for_npc(self, name: str, at: tuple[float, float] | None = None,
                     within: float | None = None) -> dict[str, Any] | None:
        """The NPC isn't in sight and its place isn't in the transport table: the game only shows
        what is within about 30 tiles, so arriving at a town's far edge it can be out of view. Walk
        to where the game data puts an NPC of that name on this map, then to the town square, then
        across the whole town, stopping as soon as it comes into view. With `at` and `within` only
        the NPC of that name within `within` of `at` counts: two share a name, and the other one
        is not the one that was asked for."""
        mid = self.map_id()
        want = name.strip().lower()
        npcs: list[dict[str, Any]] = knowledge.data().get("npcs", [])
        spots: list[tuple[int, int]] = [(int(n["x"]), int(n["y"])) for n in npcs
                 if n.get("map") == mid and (n.get("name") or "").strip().lower() == want]
        sweep: list[tuple[int, int]] = []
        for c in knowledge.cities():
            if c.get("map") == mid:
                if c.get("square_cell"):
                    spots.append((int(c["square_cell"][0]), int(c["square_cell"][1])))
                r = c.get("town_rect")
                if r:
                    # then the whole town, in steps the game's view (about 30 tiles) covers
                    sweep += [(x, y) for x in steps(int(r[0]) + 20, int(r[2]) - 20, 40)
                              for y in steps(int(r[1]) + 20, int(r[3]) - 20, 40)]
        me = self.me()
        x, y = me["x"], me["y"]
        while sweep:          # nearest next, so the sweep doesn't cross the town back and forth
            nxt = min(sweep, key=lambda c: math.hypot(c[0] - x, c[1] - y))
            sweep.remove(nxt)
            spots.append(nxt)
            x, y = nxt
        if not spots:
            return None
        self.log(_("{npc} isn't in sight - looking for it", npc=name))
        m = hazards.ground(self, mid)         # (a danger zone we farm is open: we may stand in it)
        def seen(_me: Any) -> bool:
            return self.find_npc(name, at, within) is not None
        for spot in spots:
            me = self.me()
            here = cell_on(m, me["x"], me["y"])
            here = here if m.ok(*here) else (m.nearest_walkable(here[0], here[1], 4) or here)
            cell = spot if m.ok(*spot) else m.nearest_walkable(spot[0], spot[1], 20)
            if not cell or not m.route(here, (cell[0], cell[1])):
                continue
            if self.walk_to(cell, near=seen) == "stuck":
                self.__dict__["npc_unreached"] = True       # (approach: not looked for everywhere)
            if self.map_id() != mid:
                return None
            npc = self.find_npc(name, at, within)
            if npc is not None:
                return npc
        return None

    def talk(self, name: str, at: tuple[float, float] | None = None, stand: tuple[float, float] | None = None) -> bool:
        """Walk next to the NPC, select it with the target keys and press Enter. True once its
        dialog is open."""
        if not npccheck.blind() or not npccheck.in_data(self.map_id(), name):
            return self._talk(name, at, stand) is not None       # (the blind test: what the data lacks, by its name)
        try:
            return self._talk_blind(name, at, stand)
        finally:
            self.__dict__["npcs_refused"] = set()       # nobody is left out of what comes after

    def _talk_blind(self, name: str, at: tuple[float, float] | None, stand: tuple[float, float] | None) -> bool:
        """The blind test (npccheck): a menu that isn't the one asked for is closed, nothing chosen in it,
        and so is an NPC there that says nothing; the next NPC there is asked, while there is one. A
        second look never walks the town for it."""
        self.__dict__["npcs_refused"] = set()
        for there in range(4):
            if there and self.find_npc(name, at, self.NPC_SPOT if at else None) is None:
                break
            opened = self._talk(name, at, stand)
            if opened is None:
                last: dict[str, Any] | None = self.__dict__.get("_talked_to")
                if self.talk_problem != "no answer" or last is None:
                    return False
                npccheck.refuse(as_bot(self), last)
                continue
            if npccheck.confirmed(as_bot(self), opened[0], name, at, opened[1]):
                return True
            self.close_dialogs()
            self.talk_problem = "not found"
        return False

    def _talk(self, name: str, at: tuple[float, float] | None,
              stand: tuple[float, float] | None) -> tuple[dict[str, Any], dict[str, Any]] | None:
        """(the NPC, its open dialog), or None: talk_problem says why."""
        self.talk_problem = None
        npc = self.approach(name, at, stand)
        if npc is None:
            self.talk_problem = "not found"
            return None
        me = self.me()
        if math.hypot(me["x"] - npc["x"], me["y"] - npc["y"]) > NPC_REACH:
            # the walk ended short of it (stuck): from here the target keys only reach the NPCs
            # round us, and three rounds of them were wasted before every "didn't answer"
            self.talk_problem = "out of reach"
            self.say_trouble(_("couldn't get to {npc}", npc=name))
            return None
        self.close_dialogs()
        # The target keys must pick NPCs now; whoever called talk() puts the mode back once the
        # dialog is closed (set_modes() runs again before the next fight).
        self.modes_done = False
        if not self.set_target_mode(3):
            self.say_trouble(_("couldn't switch the target key to NPCs"))
        tend = self.talk_tend
        for attempt in range(3):
            if tend is not None and not tend():
                break
            npc = self.find_npc(name, at, self.NPC_SPOT if at else None) or npc
            self.__dict__["_talked_to"] = npc          # for the blind test: whom a "no answer" is about
            # the last try with the game's own target keys: whatever selecting by id leaves out,
            # the keys did it before (live 2026-10-22 a Cable Car manager never answered)
            if not self.select_target(npc, by_keys=attempt == 2):
                continue
            self.key(self.p.get("enter_key", "enter"))
            d = self.wait_dialog(3.0) if tend is None else self._tended_dialog(tend)
            if d:
                npccheck.note(as_bot(self), npc, name, at, d)
                return npc, d
            if tend is not None and self.attackers():
                break                     # something hitting us: asked once, the fight comes first
        if tend is not None and not tend():
            self.talk_problem = "gave up"          # (the caller's reason: nothing to say of the NPC)
            return None
        self.talk_problem = "no answer"
        self.say_trouble(_("{npc} didn't answer", npc=name))
        return None

    def approach(self, name: str, at: tuple[float, float] | None = None, stand: tuple[float, float] | None = None) -> dict[str, Any] | None:
        """Walk up to the NPC on this map, into talking range. The NPC as the game sees it, or None
        (said aloud) when it can't be found or reached - or, silently, when an errand begun inside a
        danger zone (a chest) has to stop for the walk out (hazards.errand)."""
        within = self.NPC_SPOT if at else None
        npc = self.find_npc(name, at, within)
        self.__dict__["npc_unreached"] = False      # True once a walk to where it may be gave up
        if npc is None and at:
            # stop as soon as it comes into view: from there we walk to a cell beside it. Only the
            # one at that spot counts (the survey talked to Giant Rock's left airship administrator
            # twice, the right one never, 2026-10-11).
            def in_view(_me: dict[str, Any]) -> bool:
                return self.find_npc(name, at, within) is not None
            spot = stand or at
            with self._on_the_way():
                if self.walk_to((spot[0], spot[1]), near=in_view) == "stuck":
                    self.__dict__["npc_unreached"] = True
            npc = self.find_npc(name, at, within)
        if hazards.errand_over(self):
            return None
        if npc is None:
            with self._on_the_way():
                npc = self.look_for_npc(name, at, within)
        if npc is None:
            if self.__dict__.get("npc_unreached"):      # ("can't find it here" would be untrue of a place never reached)
                me = self.me()
                self.say_trouble(_("couldn't get to {npc} - stuck at {at}", npc=name,
                                   at="%d,%d" % (int(me["x"]), int(me["y"]))))
            else:
                self.say_trouble(_("can't find {npc} here", npc=name))
            return None
        m = hazards.ground(self, self.map_id())     # (a danger zone we farm is open: we may stand in it)
        if not stand or math.hypot(stand[0] - npc["x"], stand[1] - npc["y"]) > 3:
            me = self.me()
            stand = m.nearest_walkable(int(round(npc["x"])), int(round(npc["y"])) + 1, 4,
                                       m.comp_of(*cell_on(m, me["x"], me["y"])))
            if not stand:
                self.say_trouble(_("can't get next to {npc}", npc=name))
                return None
        # Stop once in talking range: the cells right by an NPC are often blocked by the NPC or its
        # counter (live 2026-10-04: four stucks in a row walking up to Apothecary Phillips).
        def in_range(me: dict[str, Any]) -> bool:
            return in_npc_talking_range(me, npc, m)
        with self._on_the_way():
            if self.walk_to((stand[0], stand[1]), near=in_range) == "stuck":
                self.stuck_in_a_row = 0   # a near miss by a counter is not a lost bot
        return None if hazards.errand_over(self) else npc
