"""The computer kept from sleeping while the bot works (keepawake.py): while a run, a character chain, an
arnebia transfer, a run carried on, a script waiting for its game or a wait goes on, and while a schedule
is still to come. The application's setting keep_awake turns it off. Looked at by a timer on the window's
own thread, which is the thread that asks Windows and takes the request back."""

from __future__ import annotations

from typing import Any

import wx

from ... import keepawake, schedule
from .base import FrameParts
from .runs import waiting_games

AWAKE_EVERY_MS = 10_000     # how often the window looks (Windows' shortest sleep delay is a minute)


def work_under_way(frame: Any) -> bool:
    """Is something going, or still to come by itself: anything Stop every bot would cancel, a character
    logged out for a while (it logs back in), or a schedule with a time ahead of it (or one waiting)."""
    if frame.bots_going() or waiting_games(frame):
        return True
    scheduler: schedule.Scheduler | None = getattr(frame, "scheduler", None)
    if scheduler is None:
        return False
    now = frame.now()
    return bool(scheduler.waiting) or any(schedule.next_due(s, now) is not None for s in scheduler.items)


class AwakeMixin(FrameParts):
    keep_awake: keepawake.KeepAwake | None = None
    awake_timer: wx.Timer | None = None

    def start_keeping_awake(self) -> None:
        self.keep_awake = keepawake.KeepAwake()
        self.awake_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.keep_awake_tick(), self.awake_timer)
        self.awake_timer.Start(AWAKE_EVERY_MS)
        self.keep_awake_tick()

    def keep_awake_tick(self) -> None:
        if self.keep_awake is not None and not self.destroyed:
            self.keep_awake.want(bool(self.s.get("keep_awake", True)) and work_under_way(self))

    def stop_keeping_awake(self) -> None:
        if self.keep_awake is not None:
            self.keep_awake.want(False)
