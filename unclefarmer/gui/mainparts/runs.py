"""What to run (the Plans and scripts list) and running it: start, stop, pause, errands, follow."""

from __future__ import annotations

import time
from typing import Any

import wx

from ... import gameinstall, schedule, settings
from ...engine import logout, plan as plans, triggers
from ...engine.runner import Run
from ...engine.script import check as check_script, login_target
from ...i18n import _
from .. import agentfix
from ..common import error, save_file
from ..plan import plan_text
from .base import FrameParts, Item, character_of, foreground_pid, profile_of, saved_item
from collections.abc import Callable

LOGIN_OPEN_RETRY = 90.0
LOGIN_START_MOST = 240.0     # seconds a game we opened has to show its agent before it is closed


def waiting_games(frame: FrameParts) -> dict[int, str]:
    """{pid: character} of the games logged out for a while (an MP wait), whose character logs back
    in there by itself."""
    bot_of: Callable[[int], Any] | None = getattr(frame, "waiting_bot", None)
    if bot_of is None:
        return {}
    return {g[0]: str(getattr(bot_of(g[0]), "profile_key", None) or "") for g in frame.games
            if logout.waiting(bot_of(g[0])) is not None}


def starting_games(frame: FrameParts) -> list[int]:
    """The games this window opened that haven't shown their agent yet: a slow one is waited for
    (opening another beside it left two signed-out games, and no login), and one that never shows
    it in LOGIN_START_MOST seconds is closed, so a new one can be opened."""
    opened: dict[int, float] = getattr(frame, "opened_games", {})
    if not opened:
        return []
    listed = {g[0] for g in frame.games}
    alive = {pid for pid, _folder in gameinstall.running_games()}
    now = frame.clock.time()
    out: list[int] = []
    for pid, at in list(opened.items()):
        if pid in listed or pid not in alive:
            del opened[pid]
        elif now - at > LOGIN_START_MOST:
            del opened[pid]
            frame.say(_("The game opened for logging in didn't start in time, so it is closed."), event=True)
            agentfix.close_then([pid], lambda _left: None, force=True)
        else:
            out.append(pid)
    return out


def run_text_and_profile(item: Item, profile: str | None) -> tuple[str | None, str | None, str | None]:
    """Read one item and resolve its optional ``login`` directive before a run is made.

    The returned error is already suitable for a dialog or a remote reply.
    """
    if item[0] == "tool" and item[1] in dict(triggers.TOOLS):
        return item[1] + "\n", profile, None
    if item[0] == "trigger" and item[1] in triggers.STAGES:
        return item[1], profile, None
    try:
        if item[0] == "plan":
            text = plans.to_script(plans.load(item[1]))
        else:
            with open(plans.script_path(item[1]), encoding="utf-8") as f:
                text = f.read()
    except (OSError, ValueError) as e:
        return None, None, _("Couldn't open it: {err}", err=e)
    problem = check_script(text)
    if problem:
        return None, None, problem
    target = login_target(text) if item[0] == "script" else None
    if target:
        matches = [known for known, _email in settings.automatic_login_profiles()
                   if target.casefold() in (known.casefold(), settings.profile_display(known).casefold())]
        if len(matches) != 1:
            return None, None, _("The script's login character is not a known saved character: {name}", name=target)
        target = matches[0]
    if profile and target and not settings.same_character(profile, target):
        return None, None, _("The scheduled character and the script's login character are different.")
    return text, profile or target, None


def chain_hook(frame: object, name: str, *args: Any) -> Any:
    """A method of the window that a part may not have (the character chain's, the shutdown's...: a
    stand-in window has none), called; None without one."""
    fn = getattr(frame, name, None)
    return fn(*args) if callable(fn) else None


def chain_owns(frame: object, pid: int | None, profile: str | None = None) -> bool:
    """The game is a going character chain's (or arnebia transfer's): no other run may start in it."""
    return bool(chain_hook(frame, "chain_owns", pid, profile)) or bool(chain_hook(frame, "transfer_owns", pid, profile))


def owner_note(frame: object, pid: int | None, remote: bool = False) -> str:
    """What says why the game can't take a run: a character chain's, or the arnebia transfer's.
    remote: the short answer to a private message."""
    if chain_hook(frame, "transfer_owns", pid, None):
        return (_("Busy - in the arnebia transfer. Send stop first.") if remote else
                _("That game is in the arnebia transfer: stop it first (Stop, Shift+F5)."))
    return _("Busy - in a character chain. Send stop first.") if remote else _("That game is in a character chain: stop the chain first (Stop, Shift+F5).")


def stoppable(frame: object, pid: int | None) -> bool:
    """Stop has something to stop on that game: a run, or a chain or transfer between its runs."""
    return pid is not None and (pid in getattr(frame, "runs", {}) or bool(chain_hook(frame, "chain_active", pid))
                                or bool(chain_hook(frame, "transfer_active", pid)))


def game_busy(frame: Any, pid: int, profile: str | None) -> str | None:
    """Why no run can start in that game now (one runs there, or it is a character chain's), or None."""
    if pid in frame.runs:
        return _("Already running.")
    if chain_owns(frame, pid, profile):
        return owner_note(frame, pid)
    return None


class RunsMixin(FrameParts):
    # ------------------------------------------------------------ what to run
    def item_label(self, item: Item) -> str:
        kind, name = item
        if kind == "tool":
            return triggers.what(name)
        if kind == "trigger":
            return _("Before farming") if name == "before" else _("After farming")
        return name if kind == "plan" else _("{name} (script)", name=name)

    def fill_runs(self, select: Item | None = None) -> None:
        self.items = [("plan", n) for n in plans.names()] + [("script", n) for n in plans.script_names()]
        labels = [self.item_label(it) for it in self.items]
        self.what.Set(labels or [_("No plans yet")])
        self.plan_list.Set(labels)
        want = select or (saved_item(self.s.get("last_run", "")) if self.s.get("last_run") else None)
        i = self.items.index(want) if want in self.items else 0
        self.what.SetSelection(i)
        if self.items:
            self.plan_list.SetSelection(self.items.index(select) if select in self.items else
                                        max(0, min(self.plan_list.GetSelection(), len(self.items) - 1)))
        self.show_summary()

    def selected_item(self) -> Item | None:
        """The plan chosen to run on the Bot tab."""
        i = self.what.GetSelection()
        return self.items[i] if 0 <= i < len(self.items) else None

    def listed_item(self) -> Item | None:
        """The plan or script selected on the Plans tab."""
        i = self.plan_list.GetSelection()
        return self.items[i] if 0 <= i < len(self.items) else None

    def active_item(self) -> Item | None:
        """The plan command's target: the Plans list there, otherwise the Bot tab's choice."""
        return self.listed_item() if self.nb.GetSelection() == 1 else self.selected_item()

    def start_from_tab(self) -> str | None:
        """The Start command (F5, the Run menu): on the Plans tab the plan or script highlighted there, from
        anywhere else the Bot tab's own choice, as the Start button there does."""
        return self.start(item=self.listed_item() if self.nb.GetSelection() == 1 else None)

    def show_summary(self) -> None:
        item = self.listed_item()
        if not item:
            self.summary.ChangeValue(_("No plans yet. Press New plan to make one."))
            return
        try:
            if item[0] == "plan":
                text = plan_text(plans.load(item[1]))
            else:
                with open(plans.script_path(item[1]), encoding="utf-8") as f:
                    text = f.read()
        except (OSError, ValueError) as e:
            text = _("Couldn't open it: {err}", err=e)
        self.summary.ChangeValue(text)

    def on_plan_key(self, evt: wx.KeyEvent) -> None:
        if wx.Window.FindFocus() is not self.plan_list:
            evt.Skip()
            return
        k = evt.GetKeyCode()
        if k in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self.edit_selected()
        elif k == wx.WXK_DELETE:
            self.delete_selected()
        else:
            evt.Skip()

    def item_text(self, item: Item) -> str:
        kind, name = item
        if kind == "tool" and name in dict(triggers.TOOLS):
            return name + "\n"
        if kind == "trigger" and name in triggers.STAGES:
            return name
        if kind == "plan":
            return plans.to_script(plans.load(name))
        with open(plans.script_path(name), encoding="utf-8") as f:
            return f.read()

    # ------------------------------------------------------------ running
    def update_buttons(self) -> None:
        """The buttons follow the selected game: another game can be started while one runs."""
        pid = self.selected_pid()
        on = pid in self.runs
        self.start_btn.Enable(pid is not None and not on and bool(self.items))
        self.stop_btn.Enable(stoppable(self, pid))      # a chain or transfer between its runs too
        self.sync_pause()
        self.what.Enable(not on and bool(self.items))
        if pid is not None and on:
            item = ("plan" if self.runs[pid].kind == "plan" else "script", self.runs[pid].title)
            if item in self.items:
                self.what.SetSelection(self.items.index(item))
    def is_paused(self, pid: int | None) -> bool:
        run = self.runs.get(pid) if pid is not None else None
        return bool(run and run.bot is not None and run.bot.paused.is_set())

    def waiting_bot(self, pid: int | None) -> Any:
        """The bot of this game that is logged out for a while (a private message's wait), or None:
        the run's, or with no run the message thread's own."""
        if pid is None:
            return None
        run = self.runs.get(pid)
        bot = run.bot if run else getattr(self.messengers.get(pid), "idle_bot_ref", None)
        return bot if logout.waiting(bot) is not None else None

    def sync_pause(self) -> None:
        """The Pause button follows the selected game's run: Pause while it runs, Go on while paused
        (a private message can pause and resume it too), Log back in now while a wait has the
        character logged out."""
        pid = self.selected_pid()
        run = self.runs.get(pid) if pid is not None else None
        waiting = self.waiting_bot(pid) is not None
        label = _("&Log back in now") if waiting else _("Go &on") if self.is_paused(pid) else _("&Pause")
        if self.pause_btn.GetLabel() != label:
            self.pause_btn.SetLabel(label)
        self.pause_btn.Enable(waiting or bool(run and run.bot is not None))

    def toggle_pause(self, pid: int | None = None) -> None:
        """Pause the run where it is - keys let go, the run not ended - or let a paused one go on.
        While paused the game is the player's: their own Shift, Ctrl and Alt work in it again."""
        pid = self.selected_pid() if pid is None else pid
        run = self.runs.get(pid) if pid is not None else None
        waiting = self.waiting_bot(pid)
        if waiting is not None:
            if logout.cut_short(waiting):
                self.say(_("Logging back in now."), run)
            self.sync_pause()
            return
        if not run or run.bot is None:
            self.say(_("The bot isn't running."))
            return
        if run.bot.paused.is_set():
            run.bot.paused.clear()
            self.say(_("Going on"), run)
        else:
            run.bot.paused.set()
            self.say(_("Paused"), run)
        self.sync_pause()
        self.label_games()

    def toggle(self) -> None:
        """The Pause key: the game window in front if it is one of ours, else the selected game."""
        pid = foreground_pid()
        if pid not in {g[0] for g in self.games}:
            pid = self.selected_pid()
        if pid in self.runs:
            self.stop(pid)
        else:
            self.start(pid)

    def automatic_login_window(self, profile: str, ours_only: bool = False) -> tuple[int | None, str]:
        """Find a window for *profile*, opening exactly one if no usable client exists.

        The eventual sign-in remains in :class:`Run`, after the game's agent is reachable.  This
        boundary only owns choosing or opening a client, which lets schedules and scripts follow
        the identical guarded sequence.
        """
        self.refresh_games()
        ours: set[int] = getattr(self, "our_games", set())
        pending = getattr(self, "pending_logins", None)
        if pending is None:
            pending = self.pending_logins = {}
        pid = next((g[0] for g in self.games if settings.is_profile_of(g[1], profile)), None)
        if pid is not None:
            pending.pop(profile, None)
            return pid, ""
        # a game logged out for a while (an MP wait) reads as signed out, and is not: its character
        # logs back in there when the wait ends - another character logged in to it took the account
        # someone needed, and the same character in a second game made the two logins fight
        waits = waiting_games(self)
        label = settings.profile_display(profile)
        if any(settings.is_profile_of(key, profile) for key in waits.values()):
            return None, _("{name} is logged out for a while and logs back in by itself", name=label)
        # ours_only (a run carried on after its game was lost): never a game the player has at its
        # login screen - a login that failed there had that game closed, by force, to open it again
        signed_out = [g[0] for g in self.games if not g[1] and g[0] not in self.runs and g[0] not in waits
                      and (not ours_only or g[0] in ours) and not chain_owns(self, g[0], profile)]
        if len(signed_out) == 1:
            pending.pop(profile, None)
            return signed_out[0], ""
        if len(signed_out) > 1:
            return None, _("{name} has more than one signed-out game; close the extras or log in first", name=label)
        if starting_games(self):
            return None, _("waiting for the game opened for {name} to start", name=label)
        opened = pending.get(profile)
        if opened is not None and time.monotonic() - opened < LOGIN_OPEN_RETRY:
            return None, _("opening a game for {name}", name=label)
        problem = self.open_client_for_login()
        if problem:
            pending.pop(profile, None)
            return None, problem
        pending[profile] = time.monotonic()
        return None, _("opening a game for {name}", name=label)

    def _game_to_start(self, profile: str | None) -> tuple[int | None, str]:
        """The selected game, else the character's own (opening one to log in): (pid, why we wait)."""
        pid = self.selected_pid()
        if pid is None:
            self.refresh_games()
            pid = self.selected_pid()
        if pid is None and profile:
            return self.automatic_login_window(profile)
        return pid, ""

    def _item_for_game(self, pid: int, item: Item | None) -> Item | None:
        """Started from inside a game window: what that character ran last, if anything."""
        if pid == self.selected_pid():
            return item
        name = next((g[1] for g in self.games if g[0] == pid), None)
        last = settings.last_run_of(self.s, name)
        return saved_item(last) if last and saved_item(last) in self.items else item

    def _game_busy(self, pid: int, profile: str | None) -> str | None:
        """Why no run can start in that game now (one runs there, or it is a character chain's), or None."""
        if pid in self.runs:
            return _("Already running.")
        if chain_owns(self, pid, profile):
            return owner_note(self, pid)
        return None

    def start(self, pid: int | None = None, item: Item | None = None, remote: bool = False,
              profile: str | None = None, schedule_mark: tuple[str, str] | None = None,
              resume_row: dict[str, Any] | None = None) -> str | None:
        """Start a bot. remote: asked by private message - no message boxes; returns what to answer.
        resume_row: carry on an interrupted run from its saved place (engine/resume.py)."""
        def fail(text: str) -> str | None:
            if remote:
                return text
            error(self, text)
            return None
        given = item
        wanted = profile                 # the scheduled character, before a script's login can name one
        item = item or self.selected_item()
        text: str | None = None
        if item:
            # read first: a script's `login` line names the character whose game it needs
            text, profile, problem = run_text_and_profile(item, wanted)
            if problem or text is None:
                return fail(problem or _("Couldn't open it."))
        if pid is None:
            pid, waiting = self._game_to_start(profile)
            if pid is None and waiting:
                self.say(waiting)
                return waiting if remote else None
        if pid is None:
            self.say(_("No game with the agent is running."))
            return None
        busy = game_busy(self, pid, profile)
        if busy is not None:
            return busy if busy == _("Already running.") else fail(busy)
        chosen = item if given else self._item_for_game(pid, item)
        if chosen != item:
            item, text = chosen, None    # that item's own steps, never the selected one's
        if not item:
            self.say(_("Make a plan first, in the Plans tab."))
            return _("There's no plan to run.")
        if text is None:
            text, profile, problem = run_text_and_profile(item, wanted)
            if problem or text is None:
                return fail(problem or _("Couldn't open it."))
        name = next((g[1] for g in self.games if g[0] == pid), None)
        if item[0] in ("plan", "script"):
            self.s["last_run"] = "%s:%s" % item
            if name:
                self.s.setdefault("last_runs", {})[settings.stable_key(name)] = "%s:%s" % item
            save_file(self, settings.save_app, self.s)      # a failed save must not stop the start
        run = Run(text, item[1], pid, self.on_log, self.on_done, clock=self.clock)
        run.locate = self.locate
        run.last_seen = self.last_seen
        run.kind = item[0]
        run.schedule = schedule_mark  # set before the thread can complete a short tool
        run.resume_row = resume_row
        run.character = settings.profile_name(name) or None   # for the log until the run reads it from the game itself
        run.profile = profile or name
        # a private-message start names no character: the one in that game now
        run.expected_profile = (profile or name or None) if remote else None
        chain_hook(self, "chain_adopt", run)   # Run, Character chain: its row's run (before it can end)
        self.runs[pid] = run
        self.last_line[pid] = _("Starting")
        self.label_games()
        self.update_buttons()
        run.start()
        self.poll()
        return _("Starting {what}.", what=item[1])

    def run_errand(self, text: str, title: str, walk: bool = False, pid: int | None = None,
                   expect: str | None = None, into_zones: bool = False) -> bool:
        """A one-off job, run like a script: a tool from the Tools menu, the Market window's own
        game (pid), or the walking assistant (walk). pid is the selected game unless given.
        Nothing starts at the login screen: the job would log in whichever character the Games
        list last named there (or stop at once), so a character must be logged in first.
        expect: the character the tool's window was opened for - the job starts only while that one
        is logged in on the game (a game closed meanwhile, or Switch account, and Clean the bag
        would have thrown away another character's list, unseen). into_zones: the Walk to window's walk,
        which may end inside a danger zone (never a script's or a message's: nothing would watch the
        character once they go on). True when the job started."""
        if pid is None:
            pid = self.selected_pid()
        if pid is None:
            self.say(_("No game with the agent is running."))
            return False
        if pid in self.runs:
            self.say(_("Stop the bot first."))
            return False
        if chain_owns(self, pid):
            self.say(owner_note(self, pid))
            return False
        snap = self.snapshot(pid)
        if not character_of(snap):
            self.say(_("Log in to the character in the game first."))
            return False
        if expect and not settings.is_profile_of(profile_of(snap), expect):
            self.say(_("{name} isn't logged in on that game any more - nothing was started.",
                       name=settings.profile_display(expect)))
            return False
        run = Run(text, title, pid, self.on_log, self.on_done, walk=walk, clock=self.clock)
        run.walk_into_zones = into_zones
        run.locate = self.locate
        run.last_seen = self.last_seen
        run.kind = "errand"
        run.profile = expect or self.character(pid)
        run.expected_profile = expect or profile_of(snap)    # a menu tool: who is in at the click
        run.character = settings.profile_name(run.profile) or None
        self.runs[pid] = run
        self.last_line[pid] = _("Starting")
        self.label_games()
        self.update_buttons()
        run.start()
        return True

    def errand_for(self, pid: int, text: str, title: str, tell: Callable[[str], None] | None = None,
                   follows: str | None = None, home: bool = False) -> str | None:
        """A job asked for by private message, run like the walking assistant (stays where it ends);
        tell(text) answers the player when it ends by itself. home: the player's `home`, which waits at
        the door of a poisoned map without its talent."""
        if pid in self.runs:
            return _("Busy - send stop first.")
        if chain_owns(self, pid):
            return owner_note(self, pid, remote=True)
        run = Run(text, title, pid, self.on_log, self.on_done, walk=True, clock=self.clock)
        run.locate = self.locate
        run.last_seen = self.last_seen
        run.tell = tell
        run.kind = "errand"
        run.follows = follows
        run.home_errand = home
        run.profile = self.character(pid)
        run.expected_profile = run.profile
        run.character = settings.profile_name(run.profile) or None
        self.runs[pid] = run
        self.last_line[pid] = _("Starting")
        self.label_games()
        self.update_buttons()
        run.start()
        return None

    def follow_for(self, pid: int, leader: str, tell: Callable[[str], None] | None = None) -> str | None:
        """'follow' from a trusted player: this game's character follows them. A run already going
        is stopped first, and following starts once it has ended. Returns what to answer."""
        run = self.runs.get(pid)
        if run and getattr(run, "follows", None) == leader.lower():
            return _("Already following you.")
        if run:
            run.stop()
            self._when_stopped(pid, lambda: self._start_follow(pid, leader, tell))
            return _("Stopping {what}, then following you.", what=run.title)
        return self._start_follow(pid, leader, tell)

    def _when_stopped(self, pid: int, then: Callable[[], object], tries: int = 0) -> None:
        if self.destroyed:
            return
        if pid in self.runs and tries < 240:          # a run can take a while to end safely
            wx.CallLater(500, self._when_stopped, pid, then, tries + 1)
        elif pid not in self.runs:
            then()
        else:
            self.say(_("The bot didn't stop in time, so it isn't following you."))

    def _start_follow(self, pid: int, leader: str, tell: Callable[[str], None] | None = None) -> str:
        # an errand that stays where it ends: no daily stop, no results, no end place
        busy = self.errand_for(pid, 'follow "%s"' % leader, _("following {name}", name=leader), tell,
                               follows=leader.lower())
        return busy or _("Following you.")

    def unfollow(self, pid: int) -> str | None:
        run = self.runs.get(pid)
        if not run or not getattr(run, "follows", None):
            return _("I'm not following anyone.")
        run.stop()
        return _("Stopped following.")

    def stop(self, pid: int | None = None) -> None:
        which = self.selected_pid() if pid is None else pid
        run = self.runs.get(which) if which is not None else None
        if run:
            chain_hook(self, "cancel_shutdown")
            self.say(_("Stopping"), run)
            run.stop()
        elif which is not None and chain_hook(self, "chain_active", which):
            chain_hook(self, "cancel_shutdown")
            chain_hook(self, "cancel_chain")   # between two characters: no run to stop, the chain itself
        elif which is not None and chain_hook(self, "transfer_active", which):
            chain_hook(self, "cancel_shutdown")
            chain_hook(self, "cancel_transfer")    # the arnebia transfer, between its two halves

    def stop_all(self) -> None:
        """Every bot, and every run waiting to carry on: a game the player closed by hand was
        opened again every minute and a half for five minutes, with no way to keep it closed."""
        chain_hook(self, "cancel_shutdown")
        cancelled = self.cancel_carry_on()
        cancelled = bool(chain_hook(self, "cancel_chain")) or cancelled
        cancelled = bool(chain_hook(self, "cancel_transfer")) or cancelled
        cancelled = bool(chain_hook(self, "cancel_waiting_schedules")) or cancelled
        if not self.runs:
            if not cancelled:
                self.say(_("No bot is running."))
            return
        self.say(_("Stopping every bot"))
        for run in list(self.runs.values()):
            run.stop()

    def cancel_waiting_schedules(self) -> bool:
        """The scheduled occurrences waiting for a free game are skipped (stopped by you), not started
        a moment after Stop every bot. True if there was one."""
        scheduler: Any = getattr(self, "scheduler", None)
        if scheduler is None:
            return False
        try:
            gone = scheduler.cancel_waiting(self.now(), _("stopped by you"))
        except OSError as e:          # kept in memory: the next tick writes it
            self.say(_("Couldn't save the schedules: {err}", err=e))
            return True
        for s in gone:
            self.say(_("{what} for {who}: {outcome} ({why})", what=schedule.item_of(s)[1], who=s["character"],
                       outcome=_(schedule.OUTCOMES["skipped"]), why=_("stopped by you")))
        return bool(gone)

    def tagged(self) -> bool:
        """With more than one game, every log line says which character it is about."""
        return len(self.games) > 1 or len(self.runs) > 1
