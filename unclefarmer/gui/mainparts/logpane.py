"""The Log tab, what the runs say, and a run that ends."""

from __future__ import annotations

import re
import subprocess
import time

import wx

from ... import applog, speech
from ...engine.botparts.parts import Where
from ...engine.runner import Run
from ...i18n import _
from ..common import ask, copy_text, error, modal
from .base import LOG_LIMIT, FrameParts


STAMP = re.compile(r"^\d\d:\d\d:\d\d  ")      # the time a run's line starts with; a line of say() has none


def without_stamp(line: str) -> str:
    """The line as it is read out and shown in Activity: the text after its time, if it has one (a
    text with two spaces in it, a map name, is not cut)."""
    return STAMP.sub("", line, count=1)


class LogMixin(FrameParts):
    # ------------------------------------------------------------ log
    def on_log(self, line: str, speak: bool = False, run: Run | None = None) -> None:
        wx.CallAfter(self._append, line, speak, run)

    def _append(self, line: str, speak: bool, run: Run | None = None, answer: bool = False) -> None:
        if self.destroyed:
            return
        if run is not None:
            self.last_line[run.pid] = without_stamp(line)
            if run.pid == self.selected_pid():
                self.fields["activity"].ChangeValue(self.last_line[run.pid])
        if run is not None and self.tagged():
            who = run.character or _("game {pid}", pid=run.pid)
            stamped = STAMP.match(line)
            line = ("%s%s: %s" % (stamped.group(0), who, line[stamped.end():]) if stamped
                    else "%s: %s" % (who, line))
        self.log_lines.append((line, bool(speak)))
        if len(self.log_lines) > LOG_LIMIT:
            del self.log_lines[:500]
            self.show_log()
        elif speak or self.log_filter.GetSelection() == 0:
            self.log_box.AppendText(line + "\n")
        if speak and (answer or self.s.get("speak", True)):
            speech.speak(without_stamp(line))

    def show_log(self) -> None:
        important = self.log_filter.GetSelection() == 1
        self.log_box.ChangeValue("".join(t + "\n" for t, imp in self.log_lines if imp or not important))
        self.log_box.SetInsertionPointEnd()

    def copy_log(self) -> None:
        if copy_text(self.log_box.GetValue()):
            speech.speak(_("Copied"))

    def copy_log_selection(self) -> None:
        start, end = self.log_box.GetSelection()
        if start != end and copy_text(self.log_box.GetValue()[start:end]):
            speech.speak(_("Copied"))

    def clear_log(self) -> None:
        if not self.log_lines:
            return
        if not ask(self, _("Clear the log? This can't be undone.")):
            return
        self.log_lines = []
        self.log_box.ChangeValue("")

    def on_done(self, reason: str, run: Run | None = None) -> None:
        wx.CallAfter(self._done, run, reason)

    def _done(self, run: Run | None, reason: str = "") -> None:
        if self.destroyed:
            return
        if run is not None:
            self.schedule_ended(run, reason)     # a scheduled run's history says how it ended
            if callable(getattr(self, "alert_run_end", None)):
                self.alert_run_end(run, reason)  # Settings, Alerts: a run that ended on trouble
        for pid, r in list(self.runs.items()):
            if r is run or (run is None and not r.is_alive()):
                place: Where | None = getattr(getattr(r, "bot", None), "start_place", None)
                if place and not getattr(r, "walk", False):
                    self.farm_starts[pid] = place      # where `home` goes once nothing runs
                del self.runs[pid]
                self.last_line.pop(pid, None)
        self.label_games()
        self.update_buttons()
        self.poll()
        if run is not None:
            self.revive(run)                     # a lost game opened again, the run carried on
            if callable(getattr(self, "chain_run_ended", None)):
                self.chain_run_ended(run)        # Run, Character chain: the next character, or the end
            if callable(getattr(self, "transfer_run_ended", None)):
                self.transfer_run_ended(run, reason)   # Tools, Arnebia transfer: the other half, or the end
        if run is not None and run.ended_by_itself and run.farmed() and run.after_stop == "shutdown":
            self.shutdown_wanted = True
        if getattr(self, "shutdown_wanted", False):
            if self.shutdown_blocked():
                self.say(_("The computer shuts down once the other bots have finished."), event=True)
            self.shutdown_if_idle()

    def shutdown_blocked(self) -> bool:
        """Something of ours is still to come, so the computer isn't shut down yet: a run, a character
        chain between two of its runs, an arnebia transfer between its halves, a lost game being closed
        or opened again, a script waiting for its character's game."""
        return bool(self.runs or getattr(self, "chain_state", None) is not None
                    or getattr(self, "transfer_job", None) is not None
                    or getattr(self, "carry_queue", None) or getattr(self, "carry_closing", None)
                    or getattr(self, "login_starts", None))

    def shutdown_if_idle(self) -> None:
        """The shutdown the setting asked for, once nothing is left to wait for (the schedules' tick looks
        again, so the last of a chain or a reopened game needs no call of its own). The setting is read
        again: one changed meanwhile asks for nothing."""
        if not getattr(self, "shutdown_wanted", False) or self.shutdown_blocked():
            return
        self.shutdown_wanted = False
        if self.s.get("after_stop") == "shutdown":
            self.shut_down()

    def cancel_shutdown(self) -> None:
        """Stop, Stop every bot: the player has the bots in hand again, so a shutdown waiting for them is off."""
        if getattr(self, "shutdown_wanted", False):
            self.shutdown_wanted = False
            self.say(_("Shutdown cancelled."))

    def shut_down(self) -> None:
        """Every bot has finished and the setting says shut down: Windows' own shutdown, forced
        (/f: no program can hold it up) after a countdown (/t), with the chance to cancel it
        (shutdown /a)."""
        secs = max(10, int(self.s.get("shutdown_delay", 60) or 60))
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.run(["shutdown", "/s", "/f", "/t", str(secs)], creationflags=flags, check=True)
        except (OSError, subprocess.CalledProcessError) as e:
            error(self, _("Couldn't shut the computer down: {err}", err=e))
            return
        self.say(_("Farming is over. The computer shuts down in {n} seconds.", n=secs), event=True)
        with modal(wx.MessageDialog(self, _("The computer shuts down in {n} seconds. Cancel the shutdown?", n=secs),
                              _("Shutting down"), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING)) as d:
            d.SetYesNoLabels(_("&Cancel the shutdown"), _("&Let it shut down"))
            if d.ShowModal() == wx.ID_YES:
                subprocess.run(["shutdown", "/a"], creationflags=flags)
                self.say(_("Shutdown cancelled."))

    def say(self, text: str, run: Run | None = None, event: bool = False) -> None:
        """A line of the window's own (a tool, the arnebia transfer, the character chain between
        two runs): shown, spoken, and in today's log file too, with the time - only the runs' own
        lines reached the file, so a player's log had nothing of a transfer that stopped.
        It answers what the player just did ("Paused", "Stopping", "Select a plan first"), so it is
        spoken whatever the box "Speak important events" says; a line that tells how a job goes on
        by itself (event: the chain, the transfer, a game lost, a schedule) follows that box."""
        self._append(text, True, run, answer=not event)
        who = (run.character or "") if run is not None else ""
        if run is not None and run.log_path is not None:
            applog.character(run.log_path, text, who=who)
        else:
            applog.write("%s  %s%s" % (time.strftime("%H:%M:%S"), who + ": " if who else "", text))
