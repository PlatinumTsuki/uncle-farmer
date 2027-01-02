"""Alerts for a player who isn't watching, all off unless chosen in Settings, Alerts: a reminder, every
few minutes, of a run left paused; and, when something goes wrong (a run ending on an error, a lost
game or a stop nobody asked for, a scheduled run missed, skipped or failed), an alarm sound and a
Windows notification. The sound is Uncle Farmer's own, so a muted game changes nothing. Looked at by
a timer on the window's own thread.

A pause is the player's alone (the Pause button or key, a private message): a wait for the server or for
the drop time is none."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import wx
import wx.adv

from ... import tones
from ...errors import carry_on
from ...i18n import _
from .base import FrameParts

ALERT_EVERY_MS = 5_000      # how often the window looks at the paused runs
ALARM_GAP = 10.0            # s: several things going wrong at once sound once
NOTICES_KEPT = 5            # notifications kept alive (wx drops one that nothing holds)
MINUTES = 5


def is_problem(run: Any) -> bool:
    """Did the run end in a way nobody asked for? Not after Stop or a game closed by force, nor when
    the player took the game (another character came in, the game gone while paused). Always for a
    lost game, a stuck character and something that failed on its own (trouble); never else for an
    expected end (a tool or Triggers run is marked failed on any stop); else an error, or a stop
    that wasn't the plan's own end."""
    if run.stop_event.is_set() or getattr(run, "closed_by_force", False) or run.end_kind == "player":
        return False
    if run.game_lost or run.end_kind == "stuck" or getattr(run, "trouble", False):
        return True
    if getattr(run, "expected_end", False):
        return False
    if run.failed:
        return True
    return run.end_kind not in ("day_over", "done") and bool(run.safety_stop)


def paused_runs(frame: Any) -> list[Any]:
    return [run for run in frame.runs.values() if run.bot is not None and run.bot.paused.is_set()]


def who(run: Any) -> str:
    return str(run.character or run.title)


class AlertsMixin(FrameParts):
    alert_timer: wx.Timer | None = None
    alarm_at = float("-inf")
    pause_clock: dict[Any, float]                   # paused run -> seen paused, or last told, at
    notices: list[wx.adv.NotificationMessage]       # the notifications still up

    def start_alerts(self) -> None:
        self.pause_clock, self.notices = {}, []
        self.alert_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.pause_tick(), self.alert_timer)
        self.alert_timer.Start(ALERT_EVERY_MS)

    def pause_tick(self) -> None:
        """A run left paused is told of every few minutes (Settings, Alerts), each on its own clock."""
        if self.destroyed:
            return
        held = self.pause_clock
        paused = paused_runs(self) if self.s.get("pause_reminder", False) else []
        for run in [r for r in held if r not in paused]:
            del held[run]
        if not paused:
            return
        now = self.clock.time()
        every = 60.0 * max(1, int(self.s.get("pause_reminder_minutes", MINUTES) or MINUTES))
        due = [run for run in paused if now - held.setdefault(run, now) >= every]
        if due:
            tones.play("reminder")
        for run in due:
            held[run] = now
            self.say(_("{name} is still paused", name=who(run)), run, event=True)

    def alert_run_end(self, run: Any, reason: str) -> None:
        """A run ended (the window's thread): an alarm when it did so on trouble."""
        if (self.s.get("alarm_sound", False) or self.s.get("alarm_notify", False)) and is_problem(run):
            self.raise_alarm(_("{name}: {why}", name=who(run), why=reason))

    def alert_problems(self, lines: Sequence[str]) -> None:
        """Scheduled runs missed, skipped or failed to start (schedule.Scheduler.problems)."""
        for line in lines:
            self.raise_alarm(line)

    def raise_alarm(self, text: str) -> None:
        if self.s.get("alarm_sound", False):
            now = self.clock.time()
            if now - self.alarm_at >= ALARM_GAP:
                self.alarm_at = now
                tones.play("alarm")
        if self.s.get("alarm_notify", False):
            self.show_notification(text)

    def show_notification(self, text: str) -> None:
        """A Windows notification; one Windows refuses is lost, the sound and the log stay."""
        try:
            note = wx.adv.NotificationMessage(_("Uncle Farmer"), text, parent=self)
            note.Show()
        except Exception as e:      # whatever wx raises: never in the way of the run's end
            carry_on(e, "showing a Windows notification")
            return
        self.notices.append(note)
        del self.notices[:-NOTICES_KEPT]

    def close_alerts(self) -> None:
        """The window closes: a notification still up would keep the app from ending."""
        notes, self.notices = getattr(self, "notices", []), []      # (none if the window never got that far)
        for note in notes:
            note.Close()
