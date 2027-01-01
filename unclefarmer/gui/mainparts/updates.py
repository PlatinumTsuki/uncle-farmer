"""Updates (updater.py): after one, checking, offering and installing."""

from __future__ import annotations

import threading
import time
import traceback
from contextlib import AbstractContextManager

import wx

from ... import __version__, applog, gameinstall, settings, updater
from ...i18n import _
from .. import agentfix
from ..changelog import ChangelogDialog
from ..common import ask_ok, ask_warning, error, info, save_file
from .base import FrameParts

BOTS_STOP_WAIT = 60          # seconds the update waits for the stopped bots to end


def blocked_text(error: object) -> str | None:
    """Plain words for an update Windows security stopped (updater.blocked_by_security), or None for any
    other failure; the technical details are in the update log."""
    if not updater.blocked_by_security(error):
        return None
    return _("Windows security blocked the update: an antivirus or Smart App Control stopped one of its files, "
             "so it wasn't installed. Uncle Farmer {v} still works. The details are in {log}.",
             v=updater.installed_version(), log=updater.LOG)


class UpdatesMixin(FrameParts):
    # ------------------------------------------------------------ updates (updater.py)
    def after_update(self) -> None:
        """Say how an update went, empty the staging folder, and look for a newer one in the background."""
        result = updater.take_result()
        mine = updater.installed_version()
        # What an older copy, which installed this version all the same, found wrong with its signature:
        # that copy closed right after saying it, so it is said again here, once
        warned = [_("Warning about the update: {why}", why=why) for why in updater.take_warnings(mine)]
        # In the background: the update copier may still be closing, and the cleanup waits for it.
        threading.Thread(target=updater.clean, kwargs={"wait": 60}, daemon=True).start()
        if result is not None and result.get("ok"):
            info(self, "\n\n".join([_("Uncle Farmer is updated to {v}.", v=mine), *warned]))
        else:
            if result is not None:
                # (a restart Windows blocked comes after the installation: not "wasn't installed")
                install = str(result.get("error") or "").split(updater.NO_RESTART, 1)[0]
                error(self, blocked_text(install)
                      or _("The update to {v} didn't finish: {why}\nUncle Farmer {cur} still works. The details "
                           "are in {log}.", v=result.get("version"), why=result.get("error"), cur=mine,
                           log=updater.LOG))
            for line in warned:
                self.say(line)
        if updater.frozen():
            # bootstrap.exe has no window: what it noted (a copier that crashed, a failed recovery or
            # restart) is told here; the app may well have been started again since
            for why in updater.take_bootstrap_errors():
                error(self, blocked_text(why)
                      or _("Uncle Farmer's update helper reported a problem: {why}\nThe details are in {log}.",
                           why=why, log=updater.LOG))
        ch = updater.channel(self.s.get("update_channel"))
        if not updater.frozen():
            applog.bootup.note("no update check: this copy runs from source")
        elif not self.s.get("check_updates", True):
            applog.bootup.note("no update check: it is off in Settings")
        else:
            def look() -> None:
                rel = updater.check(update_channel=ch)
                # one this copy would refuse is only logged: the same offer would come at every start
                if (rel and rel["version"] != self.s.get("skip_version")
                        and updater.known_refusal(rel) is None):
                    wx.CallAfter(self.offer_update, rel, True)
            threading.Thread(target=look, daemon=True).start()
            applog.bootup.note("update check (%s channel) running in the background" % ch)

    def check_updates(self) -> None:
        """Help, Check for updates. The request goes to a worker: GitHub can take its time and the
        window must not freeze (a BusyCursor only hid that)."""
        if self.destroyed:
            return
        self.say(_("Looking for a new version"))
        ch = updater.channel(self.s.get("update_channel"))

        def work() -> None:
            rel: updater.Release | None = None
            err: updater.UpdateError | None = None
            refusal: updater.UpdateError | None = None
            try:
                rel = updater.latest(update_channel=ch)
            except updater.UpdateError as e:
                err = e
                updater.log("update check (%s) failed: %s" % (ch, e), "WARNING")
            else:
                updater.log("update check (%s), asked from the Help menu: newest %s" % (
                    ch, rel["version"] if rel else "none to see"))
                if rel is not None and updater.is_newer(rel["version"], updater.installed_version()):
                    refusal = updater.known_refusal(rel)
            try:
                wx.CallAfter(self._checked_updates, rel, err, refusal)
            except RuntimeError:          # the window went away meanwhile
                pass
        threading.Thread(target=work, daemon=True).start()

    def _checked_updates(self, rel: updater.Release | None, err: updater.UpdateError | None,
                         refusal: updater.UpdateError | None = None) -> None:
        """Back on the window's thread: the newest release, or why there is none to see; refusal is why
        this copy wouldn't take it (updater.known_refusal)."""
        if self.destroyed:
            return
        self.SetStatusText("")
        dev = updater.channel(self.s.get("update_channel")) == "dev"
        mine = updater.installed_version()
        if isinstance(err, updater.RateLimited):
            info(self, str(err))
        elif err is not None:
            error(self, _("Couldn't reach GitHub to look for updates: {why}", why=err))
        elif rel is None and not updater.REPO:
            info(self, _("Uncle Farmer {v} doesn't look for updates online. New versions come as a zip: "
                         "unpack it over this folder.", v=__version__))
        elif rel is None and dev:
            info(self, _("No development build of Uncle Farmer can be seen on GitHub yet."))
        elif rel is None:
            info(self, _("No release of Uncle Farmer can be seen on GitHub yet."))
        elif not updater.is_newer(rel["version"], mine) and updater.is_dev(mine) and not dev:
            # switched back to master: a stable release is offered once one is newer than this build
            info(self, _("You have the development build {v}. The newest stable release, {stable}, is older; "
                         "the next stable release newer than your build will be offered.", v=mine,
                         stable=rel["version"]))
        elif not updater.is_newer(rel["version"], mine):
            info(self, _("Uncle Farmer {v} is the newest version.", v=mine))
        elif refusal is not None:
            error(self, _("The update to {v} can't run: {why}", v=rel["version"], why=refusal))
        else:
            self.offer_update(rel, False)

    def show_changelog(self) -> None:
        with ChangelogDialog(self) as dialog:
            dialog.ShowModal()

    def offer_update(self, rel: updater.Release, at_start: bool) -> None:
        if self.destroyed or self.updating:
            return
        if not self.IsEnabled():
            # A native modal (e.g. the startup agent question) runs its own event loop.
            # Accepting an update over it can leave MainLoop stuck after the frame is destroyed.
            wx.CallLater(250, self.offer_update, rel, at_start)
            return
        with ChangelogDialog(self, rel) as dialog:
            accepted = dialog.ShowModal() == wx.ID_OK
        if self.destroyed:
            return
        if not accepted:
            if at_start:                      # not asked again at start for this one; the Help menu still offers it
                self.s["skip_version"] = rel["version"]
                save_file(self, settings.save_app, self.s)
            return
        self.install_update(rel)

    def install_update(self, rel: updater.Release) -> None:
        if not updater.frozen():
            info(self, _("This copy runs from its source code: update it with git pull."))
            return
        if self.updating:
            return
        # What can already be known to stop the update is said now, before any game is closed for it.
        # Reading the installation takes a while on a slow disk, and the release's signature files may
        # have to be asked for again: not on the window's thread.
        self.updating = True
        if updater.must_be_signed(rel):
            self.say(_("Checking the update"))

        def check() -> None:
            failure: Exception | None = None
            try:
                updater.preflight(rel)
                updater.check_offer(rel)
            except Exception as e:      # whatever it is, the window must be given its turn back
                failure = e
                if not isinstance(e, (updater.UpdateError, OSError)):
                    updater.log(traceback.format_exc(), "ERROR")
            wx.CallAfter(self._update_checked, rel, failure)
        threading.Thread(target=check, daemon=True).start()

    def _update_checked(self, rel: updater.Release, failure: Exception | None) -> None:
        """Back on the window's thread: the answer of updater.preflight and check_offer."""
        self.updating = False
        if self.destroyed:
            return
        if failure is not None:
            updater.log("the update to %s can't run: %s" % (rel["version"], failure), "WARNING")
            error(self, blocked_text(failure) or _("The update to {v} can't run: {why}", v=rel["version"], why=failure))
            return
        if self.bots_going():           # a bot, a chain or a transfer: stopped, after a question, then it goes on
            self._stop_bots_for_update(rel)
            return
        self._close_games_then_download(rel)

    def _stop_bots_for_update(self, rel: updater.Release) -> None:
        """The update closes the games and replaces files under a bot: never silently. The player is asked;
        on Yes every bot, chain, transfer and waiting run is stopped as Stop every bot does, and the update
        goes on once they have ended (it gives up after a minute and says so)."""
        if not ask_warning(self, _("A bot, a character chain or a transfer is going (or a run is waiting to carry "
                                   "on). The update has to stop it first.\n\nStop everything and update?"),
                           _("Update")):
            updater.log("update to %s: the player kept the bots going" % rel["version"])
            return
        if not self.bots_going():       # everything ended while the question was open
            self._close_games_then_download(rel)
            return
        self.updating = True            # no second update starts while this one waits
        updater.log("update to %s: stopping every bot first" % rel["version"])
        try:
            self.stop_all()
        except Exception:
            updater.log(traceback.format_exc(), "ERROR")
            self.updating = False
            error(self, _("Couldn't stop the bots, so the update didn't start. Stop them, then update."))
            return
        self._wait_bots_stopped(rel, time.monotonic() + BOTS_STOP_WAIT)

    def _wait_bots_stopped(self, rel: updater.Release, deadline: float) -> None:
        if self.destroyed:
            return
        if not self.bots_going():
            self.updating = False
            self._close_games_then_download(rel)
            return
        if time.monotonic() >= deadline:
            self.updating = False
            updater.log("update to %s: the bots did not stop in %d seconds" % (rel["version"], BOTS_STOP_WAIT), "WARNING")
            error(self, _("The bots didn't stop within {s} seconds, so the update didn't start. Stop them, then "
                          "update.", s=BOTS_STOP_WAIT))
            return
        wx.CallLater(500, self._wait_bots_stopped, rel, deadline)

    def _close_games_then_download(self, rel: updater.Release) -> None:
        games = agentfix.running_pids()
        if games:
            # An open game holds the agent file, which the update replaces: the games close first.
            if not ask_ok(self, self._close_games_question(len(games)), _("Update")):
                return
            self.updating = True
            self._append(_("Closing every Mist World window for the update"), True)
            updater.log("closing %d Mist World windows for the update" % len(games))
            agentfix.close_then(games, lambda left: self._games_closed_for_update(rel, left))
            return
        self._download_update(rel)

    @staticmethod
    def _close_games_question(n: int) -> str:
        return _("The update reinstalls Uncle Farmer's agent, which the open games have loaded, so every Mist World "
                 "window must close first.\n\nPress OK to close them ({n} open) and update. A window that "
                 "does not close by itself within {s} seconds, or that cannot be asked to close, is ended, so "
                 "save what you need first. Start Mist World again after the update.", n=n,
                 s=int(gameinstall.CLOSE_WAIT))

    def _games_closed_for_update(self, rel: updater.Release, left: list[int]) -> None:
        self.updating = False
        if self.destroyed:
            return
        if left:
            updater.log("%d Mist World windows did not close. Update stopped." % len(left), "WARNING")
            error(self, _("Mist World windows that didn't close: {n}. Close them, then update.", n=len(left)))
            return
        self._download_update(rel)

    def _download_update(self, rel: updater.Release) -> None:
        self.updating = True
        dlg = wx.ProgressDialog(_("Update"), _("Downloading Uncle Farmer {v}", v=rel["version"]), 100, self,
                                wx.PD_APP_MODAL | wx.PD_CAN_ABORT | wx.PD_AUTO_HIDE | wx.PD_ELAPSED_TIME)
        state = {"cancel": False}       # the worker asks this; the window's thread sets it

        def progress(done: int, total: int) -> bool:
            if self.destroyed:
                return False
            try:
                wx.CallAfter(self._update_progress, dlg, state, done, total)
            except RuntimeError:
                return False
            return not state["cancel"]

        def work() -> None:
            folder: str | None = None
            err: Exception | None = None
            claim = updater.claimed("update")
            held = False
            try:
                # The completion callback owns the claim until the copier has taken it over.
                claim.__enter__()
                held = True
                zip_path = updater.download(rel, progress, must_sign=updater.must_be_signed(rel))
                wx.CallAfter(self._update_progress, dlg, state, 99, 99, _("Unpacking"))
                folder = updater.unpack(zip_path)
            except Exception as e:
                err = e
                updater.log("the update to %s stopped: %s\n%s" % (rel["version"], e, traceback.format_exc()),
                            "INFO" if str(e) == "cancelled" else "WARNING")
            try:
                wx.CallAfter(self._update_done, dlg, rel, folder, err, claim if held else None)
            except RuntimeError:
                if held:
                    claim.__exit__(None, None, None)
                updater.log("the update window closed before completion", "WARNING")
        try:
            threading.Thread(target=work, daemon=True).start()
        except Exception as err:
            updater.log("could not start the download worker\n" + traceback.format_exc(), "ERROR")
            self._update_done(dlg, rel, None, err)

    def _update_progress(self, dlg: wx.ProgressDialog, state: dict[str, bool], done: int, total: int,
                         message: str | None = None) -> None:
        if self.destroyed or not self.updating:
            state["cancel"] = True
            return
        value = min(99, done * 100 // max(1, total))
        keep = dlg.Update(value, message)[0] if message else dlg.Update(value)[0]
        if not keep:
            state["cancel"] = True

    def _update_done(self, dlg: wx.ProgressDialog, rel: updater.Release, folder: str | None,
                     err: Exception | None, claim: AbstractContextManager[None] | None = None) -> None:
        self.updating = False
        if self.destroyed:
            if claim is not None:
                claim.__exit__(None, None, None)
            return
        dlg.Destroy()
        if err is not None or folder is None:        # (no folder comes only with an error)
            if claim is not None:
                claim.__exit__(None, None, None)
            if str(err) != "cancelled":
                error(self, blocked_text(err) or _("The update didn't download: {why}", why=err))
            updater.clean()
            return
        self._apply_downloaded_update(rel, folder, claim)

    def _apply_downloaded_update(self, rel: updater.Release, folder: str,
                                 claim: AbstractContextManager[None] | None) -> None:
        if self.preparing_update:
            # one preparation at a time: the one under way keeps its state; this call's claim goes
            if claim is not None:
                claim.__exit__(None, None, None)
            return
        handed_on = False
        try:
            if self.destroyed:
                return
            games = agentfix.running_pids()
            if games:
                if not ask_ok(self, self._close_games_question(len(games)), _("Update")):
                    return
                self.updating = True
                agentfix.close_then(games, lambda left: self._games_closed_for_apply(rel, folder, claim, left))
                handed_on = True
                return
            # start_apply checks the release and the rescue copy (a SHA-256 of every file) and waits up
            # to READY_SECONDS for the copier: a worker does it, so the window never freezes meanwhile.
            # Not a daemon: a window that goes away all the same (Windows ending the session) still
            # lets it finish and cancel its copier, which nothing may then run.
            self.updating = self.preparing_update = True
            self.say(_("Preparing the update to {v}", v=rel["version"]))
            threading.Thread(target=self._prepare_apply, kwargs={"rel": rel, "folder": folder, "claim": claim},
                             daemon=False).start()
            handed_on = True
        except Exception as e:
            updater.log("the update couldn't start: %s\n%s" % (e, traceback.format_exc()), "ERROR")
            self.preparing_update = False
            if not self.destroyed:
                error(self, blocked_text(e) or _("The update couldn't start: {why}", why=e))
        finally:
            if not handed_on:         # (handed on: the games closing, or the preparation, end it)
                self.pending_update = None
                self.updating = False
            if claim is not None and not handed_on:
                claim.__exit__(None, None, None)

    def _prepare_apply(self, rel: updater.Release, folder: str, claim: AbstractContextManager[None] | None) -> None:
        """On a worker thread: start the paused copier (updater.start_apply), then hand the outcome
        to the window's thread. Nothing here touches wx but wx.CallAfter."""
        handle: updater.ApplyProcess | None = None
        err: Exception | None = None
        try:
            handle = updater.start_apply(folder, rel["version"])
        except Exception as e:
            err = e
            updater.log("the update couldn't start: %s\n%s" % (e, traceback.format_exc()), "ERROR")
        try:
            if not self.destroyed:
                wx.CallAfter(self._apply_prepared, rel, handle, err, claim)
                return
        except Exception:
            # the window or the app went away meanwhile (wx raises RuntimeError for a dead window,
            # an AssertionError when no wx.App is left): either way nobody will take the result
            pass
        # nobody is left to close the window and authorize the copier: it must never run
        if handle is not None:
            handle.cancel()
        if claim is not None:
            claim.__exit__(None, None, None)
        updater.log("the update was prepared after the window closed: not applied", "WARNING")

    def _apply_prepared(self, rel: updater.Release, handle: updater.ApplyProcess | None, err: Exception | None,
                        claim: AbstractContextManager[None] | None) -> None:
        """Back on the window's thread once start_apply has ended: close for the copier, or say why not."""
        self.preparing_update = False
        try:
            if handle is None:
                if not self.destroyed:
                    error(self, blocked_text(err) or _("The update couldn't start: {why}", why=err))
                return
            if self.destroyed:
                handle.cancel()
                return
            self.pending_update = handle
            self.close_reason = "the update to %s is ready: the paused copier awaits shutdown" % rel["version"]
            self.Close()
            if self.destroyed:
                updater.schedule_apply(handle)
            else:
                handle.cancel()
                updater.log("the update is ready but not applied: closing was cancelled")
        except Exception as e:
            updater.log("the update couldn't start: %s\n%s" % (e, traceback.format_exc()), "ERROR")
            if handle is not None:
                handle.cancel()
                if self.destroyed:
                    updater.schedule_apply(handle)  # recover after the instance lock is released
            if not self.destroyed:
                error(self, blocked_text(e) or _("The update couldn't start: {why}", why=e))
        finally:
            self.pending_update = None
            self.updating = False
            if claim is not None:
                claim.__exit__(None, None, None)

    def _games_closed_for_apply(self, rel: updater.Release, folder: str,
                                claim: AbstractContextManager[None] | None, left: list[int]) -> None:
        if left:
            self.updating = False
            if claim is not None:
                claim.__exit__(None, None, None)
            if not self.destroyed:
                error(self, _("Mist World windows that didn't close: {n}. Close them, then update.", n=len(left)))
        else:
            self._apply_downloaded_update(rel, folder, claim)
