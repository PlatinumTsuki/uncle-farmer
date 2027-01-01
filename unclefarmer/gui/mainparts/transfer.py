"""Tools, Arnebia transfer, on the main window: the lap after lap between the payer and the main
character, on one game (engine/transfer.py does each half's work and keeps the lap's state).

A step: who goes next (transfer.next_side: the main character when it has something to take, break
or sell, else the payer while it can pay, else the transfer is over); the game's character logged out
first when it isn't that one (the setting menu's Switch account, on a bot of its own connection, as
the character chain does); then that character's half, an ordinary run (`transfer give` or `transfer
take`) that logs it in by itself with its saved account. A half's end decides the next step: Stop
ends the transfer, a lost game or a failure stops it with what happened (Start carries on from the
saved state), two halves in a row with nothing done stop it too. The transfer's game is its own: no
other run starts in it while it goes. A watch every TICK_MS moves on from a step that never came.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
import wx

from ... import settings
from ...engine import logout, transfer
from ...engine.runner import Run
from ...i18n import _
from ...link import AgentLink
from .base import FrameParts
from .chain import NEXT_MS
from .runs import ACCOUNT_MOST, chain_hook, game_login_wait


STEP_MS = 3000                 # between one half's end and the next step
TICK_MS = 10000                # the transfer's watch
LOGOUT_MOST = 90.0             # seconds a logout may take before the transfer gives up
START_MOST = 120.0             # seconds a step may go without its run showing up (a login takes ~60 s)
MISSING_MOST = 3               # game list readings without the transfer's game before it is given up
IDLE_MOST = 2                  # halves in a row that did nothing: something is wrong, stop
TEXT = {"give": "end_at here\ntransfer give\n", "take": "end_at here\ntransfer take\n"}


@dataclass
class Job:
    """A going transfer, on one game."""
    pid: int
    pair: str
    phase: str = ""            # "", "logout", "run", "waiting" (the merchant), "held" (the account in use)
    held: float = 0.0          # "held": since when
    held_why: str = ""         # ... and what was last said of it
    side: str = ""             # the half going: give | take
    character: str = ""        # whose half it is (a profile key)
    stop: threading.Event = field(default_factory=threading.Event)    # set when the transfer is cancelled
    since: float = 0.0
    missing: int = 0
    idle: int = 0              # halves in a row that changed nothing
    mark: tuple[int, ...] = ()


def progress(st: transfer.State) -> tuple[int, ...]:
    """What changes when a half does something: totals, what is in hand, a wait for the merchant."""
    return (st.spent, st.received, st.pieces, len(st.stored) + len(st.bought) + len(st.taken),
            sum(st.crystals.values()) + sum(st.shards.values()), st.waits, int(st.resume_at))


class TransferMixin(FrameParts):
    transfer_job: Job | None = None
    transfer_timer: wx.Timer | None = None
    transfer_starting: bool = False      # the transfer's own start of a half: its game may be used

    # ---------------------------------------------------------------- the window
    def open_transfer(self) -> None:
        """Tools, Arnebia transfer: its settings, what it is at; Start starts it on the selected game."""
        from ..transfer import TransferDialog
        characters = [key for key, _email in settings.automatic_login_profiles()]
        with TransferDialog(self, characters, busy=self.transfer_job is not None) as d:
            answer = d.ShowModal()
        if answer == wx.ID_YES:
            self.say(self.start_transfer())

    # ---------------------------------------------------------------- the transfer's game
    def transfer_owns(self, pid: int | None, profile: str | None = None) -> bool:
        """The game is a going transfer's, and this start isn't the transfer's own: another run mustn't take it."""
        job = self.transfer_job
        return job is not None and pid is not None and pid == job.pid and not self.transfer_starting

    def transfer_active(self, pid: int) -> bool:
        job = self.transfer_job
        return job is not None and job.pid == pid

    # ---------------------------------------------------------------- starting and stopping
    def start_transfer(self, pid: int | None = None) -> str:
        """Start (or carry on) the transfer on the selected game. What was done, as one line."""
        cfg = transfer.load_settings()
        if not cfg["payer"] or not cfg["receiver"]:
            return _("Set the arnebia transfer up first: Tools, Arnebia transfer.")
        apart = transfer.two_servers(cfg["payer"], cfg["receiver"])     # (settings saved before this was checked)
        if apart:
            return apart
        if self.transfer_job is not None:
            return _("The arnebia transfer is already going.")
        pid = self.selected_pid() if pid is None else pid
        if pid is None:
            return _("No game with the agent is running.")
        if pid in self.runs:
            return _("Stop the bot first.")
        if self.chain_owns(pid):
            return _("That game is in a character chain: stop the chain first (Stop, Shift+F5).")
        if getattr(self, "chain_state", None) is not None and getattr(self.chain_state, "pid", None) == pid:
            return _("That game is in a character chain: stop the chain first (Stop, Shift+F5).")
        pair = transfer.pair_key(cfg["payer"], cfg["receiver"])
        st = transfer.load_state(pair)
        if st.over and not st.receiving():
            st.over, st.note = False, ""                  # Start again: the payer may have arnebia again
            transfer.save_state(pair, st)
        job = self.transfer_job = Job(pid, pair, since=self.clock.time(), mark=progress(st))
        if self.transfer_timer is None:
            self.transfer_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, lambda e: self.transfer_tick(), self.transfer_timer)
        self.transfer_timer.Start(TICK_MS)
        self.transfer_later(job, 0)
        return _("Starting the arnebia transfer: {payer} to {main}.", payer=settings.profile_display(cfg["payer"]),
                 main=settings.profile_display(cfg["receiver"]))

    def transfer_later(self, job: Job, ms: int = STEP_MS) -> None:
        """The next step of this transfer, later - not of another one started since."""
        def step() -> None:
            if self.transfer_job is job:
                self.transfer_step()
        if ms:
            wx.CallLater(ms, step)
        else:
            wx.CallAfter(step)

    def cancel_transfer(self, why: str | None = None) -> bool:
        """End the transfer (a half going is stopped by its own Stop). True if one was going."""
        if self.transfer_job is None:
            return False
        self.transfer_job.stop.set()            # a log-out going on a worker ends at once
        self.transfer_job = None
        if self.transfer_timer is not None:
            self.transfer_timer.Stop()
        self.say(why or _("The arnebia transfer stopped."), event=why is not None)   # (no reason: the player's Stop)
        return True

    # ---------------------------------------------------------------- one step
    def transfer_step(self) -> None:
        job = self.transfer_job
        if job is None or self.destroyed or job.phase == "logout":
            return
        cfg = transfer.load_settings()
        if transfer.pair_key(cfg["payer"], cfg["receiver"]) != job.pair:
            self.cancel_transfer(_("The arnebia transfer stopped: its characters were changed."))
            return
        st = transfer.load_state(job.pair)
        side = transfer.next_side(st)
        if side is None:
            self.transfer_over(st)
            return
        key = cfg["payer"] if side == "give" else cfg["receiver"]
        wait = st.resume_at - time.time() if side == "give" else 0.0
        if wait > 0:
            # the merchant sells no more for now: the payer goes on later (nothing to do meanwhile)
            if job.phase != "waiting":
                job.phase = "waiting"
                self.say(_("Arnebia transfer: the merchant sells no more for now - going on at {time}",
                           time=time.strftime("%H:%M", time.localtime(st.resume_at))), event=True)
            self.transfer_later(job, int(min(wait, 60.0) * 1000) + 500)
            return
        if job.phase == "waiting":
            job.phase = ""
        self.refresh_games()             # the window's rows, for what it shows
        listed = any(pid == job.pid for pid, _name, _where in self.games)
        answered, who = self.game_character(job.pid) if listed else (False, None)
        if not answered:
            job.missing += 1         # a slow answer right after a login or logout: read again first
            if job.missing >= MISSING_MOST:
                self.cancel_transfer(_("The arnebia transfer stopped: its game isn't running any more."))
            else:
                self.transfer_later(job)
            return
        job.missing = 0
        if job.pid in self.runs or self.chain_owns(job.pid):
            self.cancel_transfer(_("The arnebia transfer stopped: another bot is running in its game."))
            return
        job.side, job.character, job.since = side, key, self.clock.time()
        if not (who and settings.is_profile_of(who, key)):     # a login is to come
            held = game_login_wait(self, job.pid, key)
            if held is not None:
                self.transfer_hold(job, key, held)
                return
        job.held = 0.0
        if job.phase == "held":
            job.phase = ""
        if who and not settings.is_profile_of(who, key):
            job.phase = "logout"
            self.say(_("Arnebia transfer: logging {old} out for {new}", old=settings.profile_display(who),
                       new=settings.profile_display(key)), event=True)
            self.transfer_log_out(job, who)
            return
        job.phase = "run"
        self.transfer_starting = True
        try:
            self.transfer_start_half(job, side, key)
        finally:
            self.transfer_starting = False
        self.say(_("Arnebia transfer: {name} {what}", name=settings.profile_display(key),
                   what=_("pays (buys, enhances, stores)") if side == "give" else
                   _("takes out, breaks down and sells")), event=True)

    def transfer_hold(self, job: Job, key: str, why: str) -> None:
        """The half's character can't be logged in just now (its account is in use): the transfer waits
        for it as a schedule does, then stops, its place kept. Said once for each reason."""
        now = self.clock.time()
        if not job.held:
            job.held, job.held_why = now, ""
        if now - job.held >= ACCOUNT_MOST:
            self.cancel_transfer(_("The arnebia transfer stopped: {why}. Start carries on where it was.", why=why))
            return
        job.phase = "held"         # (meanwhile this transfer holds no account of its own: runs.account_holders)
        if why != job.held_why:
            job.held_why = why
            self.say(_("Arnebia transfer: {name} is waiting: {why}", name=settings.profile_display(key), why=why),
                     event=True)
        self.transfer_later(job, TICK_MS)

    def transfer_start_half(self, job: Job, side: str, key: str) -> None:
        """That character's half as an ordinary run, which logs it in by itself at the login screen."""
        run = Run(TEXT[side], _("Arnebia transfer"), job.pid, self.on_log, self.on_done, clock=self.clock)
        run.locate = self.locate
        run.last_seen = self.last_seen
        run.kind = "tool"
        run.in_transfer = True
        run.transfer_job = job          # its end is this transfer's, not one started since
        run.profile = key
        run.character = settings.profile_name(key) or None
        chain_hook(self, "drop_silent_look", job.pid, key)
        self.runs[job.pid] = run
        self.last_line[job.pid] = _("Starting")
        self.label_games()
        self.update_buttons()
        run.start()
        self.poll()

    def transfer_log_out(self, job: Job, key: str) -> None:
        """The game's character out to the login screen, on a bot of its own connection; the
        transfer hears back in any case (transfer_logged_out)."""
        pid = job.pid

        def work() -> None:
            why: str | None = None
            try:
                from ...engine.bot import Bot
                with AgentLink(pid=pid, timeout=5) as link:
                    if link.send("arm") != "armed":
                        why = _("the game wouldn't take orders")
                    else:
                        b = Bot(link, settings.load_profile(key), self.transfer_log, job.stop,
                                clock=self.clock)
                        b.profile_key = key
                        why = logout.log_out(b)
            except Exception as e:      # Stopped, a game lost or frozen meanwhile: said, never lost
                why = str(e) or e.__class__.__name__
            finally:
                wx.CallAfter(self.transfer_logged_out, job, why)
        threading.Thread(target=work, name="transfer-logout", daemon=True).start()

    def transfer_log(self, line: str, speak: bool = False) -> None:
        wx.CallAfter(self.say, line, None, True)      # what a bot reports while it logs out: an event

    def transfer_logged_out(self, job: Job, why: str | None) -> None:
        if self.transfer_job is not job or self.destroyed:
            return
        job.phase = ""
        if why is not None:
            self.cancel_transfer(_("The arnebia transfer stopped: logging out didn't work ({why})", why=why))
            return
        self.transfer_later(job, NEXT_MS)

    # ---------------------------------------------------------------- a half's end
    def transfer_run_ended(self, run: Run, reason: str = "") -> None:
        """From _done: a half of the transfer ended (reason: the run's own words for its end)."""
        job = self.transfer_job
        if job is None or not getattr(run, "in_transfer", False) or getattr(run, "transfer_job", job) is not job:
            return
        job.phase = ""
        st = transfer.load_state(job.pair)
        if run.stop_event.is_set():
            self.cancel_transfer(_("The arnebia transfer stopped. Start carries on where it was."))
            return
        if run.game_lost:
            self.cancel_transfer(_("The arnebia transfer stopped: the game was lost. Open it again, then Start "
                                   "carries on where it was."))
            return
        if run.failed:
            why = st.note or reason or _("see the log")
            if st.over and not st.receiving():
                self.transfer_over(st)
            else:
                self.cancel_transfer(_("The arnebia transfer stopped: {why}. Start carries on where it was.", why=why))
            return
        now = progress(st)
        waiting = st.resume_at > time.time()           # the merchant's wait: nothing to do yet is no failure
        job.idle = job.idle + 1 if now == job.mark and not waiting else 0
        job.mark = now
        if job.idle >= IDLE_MOST:
            self.cancel_transfer(_("The arnebia transfer stopped: two halves in a row did nothing ({why}).",
                                   why=st.note or _("see the log")))
            return
        self.transfer_later(job, NEXT_MS)

    def transfer_tick(self) -> None:
        """The transfer's watch: a step that never came is moved on from."""
        job = self.transfer_job
        if job is None or self.destroyed:
            return
        now = self.clock.time()
        if job.phase == "logout" and now - job.since > LOGOUT_MOST:
            self.cancel_transfer(_("The arnebia transfer stopped: logging out didn't answer"))
        elif job.phase == "run" and job.pid not in self.runs and now - job.since > START_MOST:
            self.cancel_transfer(_("The arnebia transfer stopped: the half of {name} never started",
                                   name=settings.profile_display(job.character)))

    def transfer_over(self, st: transfer.State) -> None:
        """Nothing more to give or take: say what came of it."""
        lost = max(0, st.spent - st.received)
        self.cancel_transfer(_("The arnebia transfer is over ({why}): the payer spent {spent}, the main character "
                               "received {received} ({share}%), {lost} lost on the way; {n} pieces in {laps} laps.",
                               why=st.note or _("nothing more to hand over"), spent=money(st.spent),
                               received=money(st.received), share=share(st), lost=money(lost), n=st.pieces,
                               laps=st.laps))


def money(n: int) -> str:
    return "{:,}".format(n)


def share(st: transfer.State) -> int:
    return round(100 * st.received / st.spent) if st.spent else 0
