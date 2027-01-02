"""What a deleted plan, script or keyboard profile leaves behind, on the main window: it is told after the
deletion, enabled again when the thing is made again, and listed in Run, Disabled items (the files and the
rules are in engine/lost.py).

The window says what was disabled in a box that is read when it opens (the player's screen reader may cut a
line spoken as the confirmation box closes and the focus moves), keeps one line for each item in the log, and
reminds the player when the app starts if anything is still disabled. What was enabled again by a new plan or
script is said a moment after the window that made it has closed, for the same reason.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import TYPE_CHECKING

import wx

from ... import applog, schedule, settings, speech
from ...engine import chain, lost, uses
from ...errors import carry_on
from ...i18n import _
from ..common import warn
from .base import FrameParts

if TYPE_CHECKING:
    from ...engine.lost import Entry

SAY_LATER_MS = 700        # after the window that made the plan has closed and the focus has moved on


class LostItemsMixin(FrameParts):
    lost_pending: bool = False      # something is disabled by a deletion: only then are the files looked at again
    lost_said: frozenset[str] = frozenset()     # what stays as it is and was said already (Back.standing): said once

    def lost_scheduler(self) -> schedule.Scheduler | None:
        """The schedules the window keeps (None before it has started them)."""
        return getattr(self, "scheduler", None)

    def lost_found(self, kind: str, name: str, **where: str) -> uses.Found:
        """What names the plan, script or keyboard profile: asked before it is deleted."""
        return uses.found(kind, name, scheduler=self.lost_scheduler(), **where)

    def lost_say_later(self, text: str, event: bool = False) -> None:
        """say(), a moment later: after the window that closed, and the focus that moved, have been announced."""
        if SAY_LATER_MS <= 0:
            self.say(text, event=event)
        else:
            wx.CallLater(SAY_LATER_MS, lambda: None if self.destroyed else self.say(text, event=event))

    # ------------------------------------------------------------ deleting
    def lost_after_delete(self, kind: str, name: str, refs: uses.Found, parent: wx.Window | None = None) -> None:
        """The plan, script or keyboard profile is deleted: what named it is disabled, and the player is told in a
        box (one line each in the log). Nothing is said when nothing named it."""
        res = lost.disable(kind, name, refs, self.lost_scheduler(), self.now())
        for line in res.lines:
            applog.write(line)
        if res.total():
            self.lost_pending = True
            self.refresh_chain_rows()
        text = res.spoken(kind, name)
        if text:
            self.on_log(text)
            warn(parent or self, text)
            speech.answered()           # the box said what was done: a list's key that asked for the deletion adds nothing

    # ------------------------------------------------------------ renaming
    def lost_after_rename(self, kind: str, old: str, new: str, refs: uses.Found, parent: wx.Window | None = None) -> str | None:
        """The plan or script `old` is now called `new`: what named the old name names the new one (refs: what
        named it, asked before the old file was deleted). The text for the box the window shows (the one
        warning of a rename), or None when nothing named it."""
        res = lost.follow(kind, old, new, refs, self.lost_scheduler(), self.now())
        favorites: Callable[[str, str, str], None] | None = getattr(self, "rename_favorites", None)
        if favorites is not None:       # the favorites kept in the settings follow too
            favorites(kind, old, new)
        for line in res.lines:
            applog.write(line)
        if res.total():
            self.refresh_chain_rows()
        text = res.spoken(kind, old, new)
        if text:
            self.on_log(text)
        return text or None

    # ------------------------------------------------------------ made again
    def restore_lost(self, *, start: bool = False) -> bool:
        """Enable again what a deleted thing had disabled, for each one that is there again, and say so. Cheap
        when nothing is disabled (the files are only looked at then). start: the app has just started, so
        everything is looked at, and the player is reminded of what is still disabled. What stays disabled is
        said when it comes up, not at each look (this is called at every change of the lists, and at every step
        of a chain). True when something was enabled again."""
        if not start and not self.lost_pending:
            return False
        try:
            back, _listing = lost.restore(self.lost_scheduler(), self.now(), self.lost_said)
        except Exception as e:                        # the files are the player's: never a reason to stop the window
            carry_on(e, "enabling again what a deleted thing had disabled")
            return False
        self.lost_pending, self.lost_said = back.left > 0, back.standing
        for line in back.lines:
            applog.write(line)
        if back.total():
            self.refresh_chain_rows()
        text = back.spoken()
        if text:
            self.lost_say_later(text, event=start)
        if start and self.lost_pending:
            self.lost_say_later(lost.reminder(back.left), event=True)
        return back.total() > 0

    def refresh_chain_rows(self) -> None:
        """A chain that is going keeps the rows it started with: give them the plan and the mark the file has
        now (a row disabled, or enabled again, or whose plan was renamed, while the chain runs: the next step
        takes it as it is now)."""
        st = self.chain_state
        if st is None:
            return
        try:
            rows, _end = chain.load()
        except Exception as e:
            carry_on(e, "reading the chain to refresh its marks")
            return
        fresh = {r.profile: r for r in rows if r.do == "plan"}
        st.rows = [dataclasses.replace(r, plan=fresh[r.profile].plan, lost=fresh[r.profile].lost)
                   if r.do == "plan" and r.profile in fresh else r for r in st.rows]

    # ------------------------------------------------------------ the list
    def open_disabled(self) -> None:
        """Run, Disabled items."""
        from ..disabled import DisabledDialog
        with DisabledDialog(self, self.lost_scheduler(), self.now) as d:
            d.ShowModal()
            go, self.lost_pending = d.go, d.remaining > 0
        self.refresh_chain_rows()
        self.fill_runs()
        if go is not None:
            self.open_place_of(go)

    def open_place_of(self, entry: Entry) -> None:
        """The window an item is set in, for the player to repair it there."""
        if entry.where == uses.SCHEDULE:
            self.open_schedules()
        elif entry.where == uses.CHAIN:
            self.open_chain()
        elif entry.where == uses.AUTOPILOT:
            from .editing import active_profile
            if active_profile(self) and settings.is_profile_of(active_profile(self), entry.owner):
                self.open_autopilot()
            else:
                self.say(_("Log {name} in on the selected game first, then open Run, Autopilot.",
                           name=settings.profile_display(entry.owner)))
        elif entry.where == uses.LIST:
            from ..profile import ProfileDialog
            with ProfileDialog(self, entry.owner, self.s.get("game_folder", "")) as d:
                d.ShowModal()
        else:
            from ..scripts import ScriptDialog
            with ScriptDialog(self, entry.owner, follower=self) as d:
                d.ShowModal()
            self.fill_runs()
