"""Run, Character chain, on the main window: several characters farm one after the other in one game
(engine/chain.py has the rows, the day's marks and what a run's end means).

One chain at a time, on the game selected when it starts. A step: the next row (chain.next_row); the
game's character logged out first when it isn't that row's (the setting menu's Switch account, on a
bot of its own connection, as `wait` does with no run going); then the row's run, which logs the
row's character in by itself (the saved account, as a schedule does). A run's end (_done) tells the
chain what comes next. Stop, or Stop every bot, ends the chain too, between two characters as well.
A run's lost game that isn't opened again doesn't end the chain: the next row gets another game, which
the window opens.

The chain's game is the chain's: no other run starts in it while the chain goes (Start, a schedule,
a carry-on, `start` by private message), but the carried-on run of its own row after a lost game,
which becomes the row's again. Every delayed step belongs to one chain: a chain stopped and started
again isn't driven by the old one's steps. A watch every TICK_MS moves on from a step that never
came (a logout that never answered, a run that never started).
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

import wx

from ... import daily, gameinstall, settings
from ...engine import autopilot, chain, logout, lost, resume
from ...i18n import _
from ...link import AgentError, AgentLink
from ..autopilot import plan_text
from .base import FrameParts, Item
from .runs import ACCOUNT_MOST, chain_hook, game_login_wait

if TYPE_CHECKING:
    from ...engine.runner import Run

STEP_MS = 3000                 # before reading the game again (a slow answer, nothing to run)
NEXT_MS = 500                  # between one character's end (or logout) and the next step: the next
                               # character can log in as soon as the last one has left (about 1 s)
TICK_MS = 10000                # the chain's watch
WAIT_MOST = 12 * 60.0          # seconds a lost game's carried-on run may take to show up
LOGOUT_MOST = 90.0             # seconds a logout may take before the chain gives up
START_MOST = 60.0              # seconds a step may go without the row's run showing up
MISSING_MOST = 3               # game list readings without the chain's game before it is given up


class ChainMixin(FrameParts):
    chain_state: chain.State | None = None
    chain_timer: wx.Timer | None = None
    chain_starting: bool = False   # the chain's own start() call: its game may be used

    # ---------------------------------------------------------------- the window
    def open_chain(self) -> None:
        """Run, Character chain: its rows and end; Start the chain starts it on the selected game."""
        from ...engine import plan as plans
        from ..chain import ChainDialog
        characters = [key for key, _email in settings.automatic_login_profiles()]
        with ChainDialog(self, characters, plans.names()) as d:
            answer = d.ShowModal()
        if answer == wx.ID_YES:
            self.say(self.start_chain())

    # ---------------------------------------------------------------- the chain's game
    def chain_owns(self, pid: int | None, profile: str | None = None) -> bool:
        """The game is a going chain's, and this start isn't the chain's own (nor the carried-on run
        of its row): another run mustn't take it."""
        st = self.chain_state
        if st is None or pid is None or pid != st.pid or self.chain_starting:
            return False
        own_row = st.waiting and st.current is not None and profile is not None \
            and settings.same_character(profile, st.current.profile)
        return not own_row

    def chain_adopt(self, run: Run) -> None:
        """A run just started (RunsMixin.start): the chain's own, or its row's carried-on run after a
        lost game (possibly in another game, opened again) - it becomes the row's run."""
        st = self.chain_state
        if st is None or st.current is None:
            return
        if self.chain_starting or (st.waiting and settings.same_character(run.profile or "", st.current.profile)):
            run.in_chain = True
            if self.chain_starting:      # (a place given to the row's new try: no game was opened for it)
                run.place_only = run.resume_row is not None
            st.pid, st.waiting = run.pid, 0.0
            st.phase, st.since = "run", self.clock.time()

    # ---------------------------------------------------------------- starting and stopping
    def start_chain(self, pid: int | None = None) -> str:
        """Start the saved chain on the selected game (pid). What was done, as one line."""
        rows, end = chain.load()
        if not rows:
            return _("The character chain is empty: add characters in Run, Character chain first.")
        if self.chain_state is not None:
            return _("A character chain is already going.")
        pid = self.selected_pid() if pid is None else pid
        if pid is None:
            return _("No game with the agent is running.")
        if pid in self.runs:
            return _("Stop the bot first.")
        if getattr(self, "transfer_job", None) is not None and callable(getattr(self, "transfer_owns", None)) \
                and self.transfer_owns(pid):
            return _("That game is in the arnebia transfer: stop it first (Stop, Shift+F5).")
        st = self.chain_state = chain.State(pid, rows, end)
        st.since = self.clock.time()
        if self.chain_timer is None:
            self.chain_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, lambda e: self.chain_tick(), self.chain_timer)
        self.chain_timer.Start(TICK_MS)
        self.say(_("Character chain: {n} characters, one after the other", n=len(rows)))
        if all(row.lost for row in rows):
            self.say(_("Character chain: every row is disabled, its plan was deleted. Run, Disabled items lists "
                       "them."), event=True)
        self.chain_later(st, 0)
        return _("Starting the character chain.")

    def chain_later(self, st: chain.State, ms: int = STEP_MS) -> None:
        """The next step of this chain, later - not of another one started since."""
        def step() -> None:
            if self.chain_state is st:
                self.chain_step()
        if ms:
            wx.CallLater(ms, step)
        else:
            wx.CallAfter(step)

    def cancel_chain(self, why: str | None = None) -> bool:
        """End the chain (the run going, if any, is stopped by its own Stop). True if one was going."""
        st = self.chain_state
        if st is None:
            return False
        st.stop.set()                    # a logout going on a worker ends at once, and is not the next chain's
        self.chain_state = None
        if st.waiting and st.current is not None and st.current.do == "gather":
            self.cancel_carry_on(st.current.profile)
        for key, row in st.own_places.items():      # (no new try to come: forgotten, as a run given up is)
            if resume.get(key) == row:
                resume.clear(key)
        if self.chain_timer is not None:
            self.chain_timer.Stop()
        self.say(why or _("The character chain stopped."), event=why is not None)   # (no reason: the player's Stop)
        return True

    def chain_active(self, pid: int) -> bool:
        st = self.chain_state
        return st is not None and st.pid == pid

    def chain_next(self, pid: int) -> str | None:
        """`next` by private message: this character is done, the next one comes. None when no
        chain runs on that game, else the answer."""
        st = self.chain_state
        run = self.runs.get(pid)
        if st is None or st.pid != pid or st.phase != "run" or run is None or not run.in_chain:
            return None
        st.advance = True
        run.stop()
        return _("Moving on to the next character of the chain.")

    # ---------------------------------------------------------------- one step
    def chain_step(self) -> None:
        st = self.chain_state
        if st is None or self.destroyed or st.phase == "logout":
            return
        if self.lost_pending and self.restore_lost():
            # a plan made again meanwhile enabled what its deletion disabled: the lists show what is there now
            # (only then: the lists are not rebuilt, and the player's choice in them is not reset, at every step)
            self.fill_runs()
        _end, blocked = daily.plan(settings.load_app())
        st.advance = False
        rows = [row for row in st.rows if row.do == "gather"] if blocked or st.gather_only else st.rows
        row = chain.next_row(rows, chain.done_today(), st.failed)
        if row is None:
            why = _("The character chain is over: the day's farming is over.") if st.gather_only else None
            self.chain_over(_("The character chain is over: the day's farming is over (the drop time resets at "
                              "{reset}).", reset=blocked) if blocked else why)
            return
        self.refresh_games()             # the window's rows, for what it shows
        if st.lost_game and self.chain_gone(st):
            self.chain_new_game(st, row)
            return
        answered, who = self.chain_look(st)
        if not answered:
            return
        if st.pid in self.runs:
            self.cancel_chain(_("The character chain stopped: another bot is running in its game."))
            return
        st.current, st.since = row, self.clock.time()
        why = self.chain_row_off(row)
        if why is not None:              # said before the game's character is changed for a row with nothing to run
            st.failed[row.profile] = chain.TRIES
            self.say(why, event=True)
            self.chain_later(st)
            return
        if not (who and settings.is_profile_of(who, row.profile)):     # a login is to come
            held = game_login_wait(self, st.pid, row.profile)
            if held is not None:
                self.chain_hold(st, row, held)
                return
        st.held = 0.0
        if st.phase == "held":
            st.phase = ""
        if who and not settings.is_profile_of(who, row.profile):
            st.phase = "logout"
            self.say(_("Character chain: logging {old} out for {new}", old=settings.profile_display(who),
                       new=settings.profile_display(row.profile)), event=True)
            self.chain_log_out(st, who)
            return
        item = self.chain_item(row)
        if item is None:
            st.failed[row.profile] = chain.TRIES
            self.say(_("Character chain: {name} has nothing to run (its plan or its Autopilot day isn't there) - "
                       "left out today", name=settings.profile_display(row.profile)), event=True)
            self.chain_later(st)
            return
        st.phase = "run"
        self.chain_starting = True
        try:
            answer = self.start(st.pid, item, remote=True, profile=row.profile,
                                resume_row=self.chain_place(st, row, item))
        finally:
            self.chain_starting = False
        run = self.runs.get(st.pid)
        if run is None or not run.in_chain:
            st.failed[row.profile] = st.failed.get(row.profile, 0) + 1
            st.phase = ""
            self.say(_("Character chain: {name} didn't start: {why}", name=settings.profile_display(row.profile),
                       why=answer), event=True)
            self.chain_later(st)
            return
        self.say(_("Character chain: {name}, {what}", name=settings.profile_display(row.profile),
                   what=self.item_label(item)), event=True)

    # ---------------------------------------------------------------- the place of a row's lost run
    def chain_note_lost(self, st: chain.State, run: Run) -> None:
        """The current row's run lost its game: should the row be tried again, it carries on (chain_place).
        A plan's or script's place is in the file (engine/resume.py); Gathering keeps none there, only the
        bag the run began with."""
        row = st.current
        if row is None:
            return
        bag = resume.bag_row(getattr(run, "bot", None))
        kept = st.kept.get(row.profile, ("", {}))[1] if bag is None else {"bag_start": bag}
        st.kept[row.profile] = (run.profile or row.profile, kept)

    def chain_place(self, st: chain.State, row: chain.Row, item: Item) -> dict[str, Any] | None:
        """Where the row's run starts from (start's resume_row). None, its beginning, but for a row whose
        run lost its game: then the place kept of that very plan or script today, so that what it had done
        (purchases, sales) isn't done again - none is left once a run of it ended by itself or was stopped.
        For Gathering, the bag that run began with: what it had picked up stays its own."""
        if row.profile not in st.kept:
            return None
        key, bag = st.kept[row.profile]
        if item == chain.GATHERING:
            return dict(bag) or None
        saved = resume.get(key)
        if saved is None or resume.item_of(saved) != item or saved.get("day") != daily.game_day():
            return None
        return saved

    def chain_keeps_place(self, key: str, busy: bool = False) -> bool:
        """Is this character's lost run the current row's, and will the chain try that row again? Then the
        run's place is kept for that try (CarryOnMixin). busy: given up with its account in use - the row
        goes to the end once (chain_put_off); else it counts as a failed try."""
        st = self.chain_state
        if st is None or st.current is None or not (st.waiting or st.phase == "run") \
                or not settings.same_character(key, st.current.profile):
            return False
        if busy:
            return st.current.profile not in st.put_off
        return st.failed.get(st.current.profile, 0) + 1 < chain.TRIES

    def chain_kept_place(self, key: str) -> None:
        """A lost run's place was kept for the chain's new try alone: should the chain end first, it goes
        (cancel_chain) - offered at the next start, a run the player stopped would go on."""
        st = self.chain_state
        row = resume.get(key)
        if st is not None and row is not None:
            st.own_places[key] = row

    def chain_look(self, st: chain.State) -> tuple[bool, str | None]:
        """(the chain's game answers, who is in it). When it doesn't: the step comes again (a slow answer
        right after a login or logout), and after MISSING_MOST readings its lost game is left for another,
        or else the chain stops."""
        listed = any(pid == st.pid for pid, _name, _where in self.games)
        answered, who = self.game_character(st.pid) if listed else (False, None)
        if answered:
            st.lost_game, st.missing = False, 0      # (still there after all, or never lost)
            return True, who
        st.missing += 1
        if st.missing < MISSING_MOST:
            self.chain_later(st)
        elif st.lost_game:
            self.chain_leave_game(st)
        else:
            self.cancel_chain(_("The character chain stopped: its game isn't running any more."))
        return False, None

    def chain_hold(self, st: chain.State, row: chain.Row, why: str) -> None:
        """The row's character can't be logged in just now (its account is in use): the chain waits for it
        as a schedule does, then puts it off to the end (chain_put_off). Said once for each reason."""
        now = self.clock.time()
        name = settings.profile_display(row.profile)
        if not st.held or st.held_row != row.profile:
            st.held, st.held_row, st.held_why = now, row.profile, ""
        if now - st.held >= ACCOUNT_MOST:
            st.held, st.phase = 0.0, ""
            self.chain_put_off(st, row, why)
            return
        st.phase = "held"          # (meanwhile this chain holds no account of its own: runs.account_holders)
        if why != st.held_why:
            st.held_why = why
            self.say(_("Character chain: {name} is waiting: {why}", name=name, why=why), event=True)
        self.chain_later(st, TICK_MS)

    def chain_put_off(self, st: chain.State, row: chain.Row, why: str) -> None:
        """The row's account stayed in use for the whole wait: its character goes to the end of the chain for
        one more try, and is left out when that one ends the same way."""
        name = settings.profile_display(row.profile)
        if chain.put_at_end(st, row.profile):
            self.say(_("Character chain: {name} goes to the end of the chain for one more try: {why}",
                       name=name, why=why), event=True)
        else:
            st.failed[row.profile] = chain.TRIES
            self.say(_("Character chain: {name} didn't start: {why}", name=name, why=why), event=True)
        self.chain_later(st)

    def chain_account_busy(self, key: str, why: str) -> None:
        """The run of the chain's row, waiting to carry on after a lost game, was given up with its account
        still in use (CarryOnMixin.carry_tick): put off like a row that never started. Its game was closed,
        and nothing will open it again for this row: the next one gets another (chain_new_game)."""
        st = self.chain_state
        if st is None or not st.waiting or st.current is None or not settings.same_character(key, st.current.profile):
            return
        st.waiting, st.phase = 0.0, ""
        st.lost_game = True
        self.chain_put_off(st, st.current, why)

    def chain_gone(self, st: chain.State) -> bool:
        """The chain's game isn't running at all."""
        return st.pid not in {pid for pid, _folder in gameinstall.running_games()}

    def chain_between_games(self) -> bool:
        """A chain whose lost game is gone and not replaced yet: Stop ends it, whatever game is selected."""
        st = self.chain_state
        return st is not None and st.lost_game and self.chain_gone(st)

    def chain_leave_game(self, st: chain.State) -> None:
        """The chain's lost game still runs and doesn't answer (frozen): left open as it is, never picked for
        a row again, and the next row gets another (chain_new_game)."""
        ours: set[int] = getattr(self, "our_games", set())
        ours.discard(st.pid)
        st.pid, st.missing = 0, 0            # (no game: Stop anywhere ends the chain meanwhile)
        self.say(_("Character chain: its game doesn't answer, so the chain goes on in another one"), event=True)
        self.chain_later(st, NEXT_MS)

    def chain_player_closed(self, pid: int, run: Run | None = None) -> bool:
        """The player closed that game by force: the chain gets no other game for it."""
        return bool(getattr(run, "closed_by_force", False)) or pid in getattr(self, "killing_games", ())

    def chain_new_game(self, st: chain.State, row: chain.Row) -> None:
        """The chain's game is gone: a game for the next row - a signed-out one this window opened, or a
        new one, as for a run carried on after a lost game - once its account is free. The row's run logs
        its character in there, as anywhere."""
        st.current, st.since = row, self.clock.time()
        why = self.chain_row_off(row)
        if why is not None:
            st.failed[row.profile] = chain.TRIES
            self.say(why, event=True)
            self.chain_later(st)
            return
        held = game_login_wait(self, st.pid, row.profile)
        if held is not None:
            st.opening = 0.0
            self.chain_hold(st, row, held)
            return
        st.held = 0.0
        if st.phase == "held":
            st.phase = ""
        pid, waiting = self.automatic_login_window(row.profile, ours_only=True)
        if pid is not None:
            st.pid, st.lost_game, st.opening, st.missing = pid, False, 0.0, 0
            self.chain_later(st, NEXT_MS)
            return
        if not st.opening:
            st.opening = self.clock.time()
            self.say(_("Character chain: {name} is waiting: {why}", name=settings.profile_display(row.profile),
                       why=waiting), event=True)
        elif self.clock.time() - st.opening >= WAIT_MOST:
            self.cancel_chain(_("The character chain stopped: its game isn't running any more."))
            return
        self.chain_later(st, TICK_MS)

    def chain_row_off(self, row: chain.Row) -> str | None:
        """Why the row has nothing to run today, as the line to say (None: it has something). A row whose plan
        was deleted is disabled (engine/lost.py), and one whose plan or Autopilot day isn't there has nothing:
        either is left out, before anything is done to the game's character."""
        name = settings.profile_display(row.profile)
        nothing = _("Character chain: {name} has nothing to run (its plan or its Autopilot day isn't there) - "
                    "left out today", name=name)
        if row.do == "plan":
            if row.lost:
                return _("Character chain: {name} is disabled, {lost} was deleted - left out today", name=name,
                         lost=lost.thing(row.lost))
            return nothing if ("plan", row.plan) not in self.items else None
        if row.do != "autopilot":
            return None
        p = settings.load_profile(row.profile)
        gone = lost.day_lost(p, self.items)
        if gone:
            return _("Character chain: {name} is disabled, {lost} was deleted - left out today", name=name,
                     lost=lost.thing(gone))
        return nothing if lost.day_dead(p, row.profile, self.items, named=False) else None

    def chain_item(self, row: chain.Row) -> Item | None:
        """Resolve the row to the same item a standalone run would start."""
        if row.do == "gather":
            return chain.GATHERING
        if row.do == "plan":
            item: Item = ("plan", row.plan)
            return item if item in self.items else None
        p = settings.load_profile(row.profile)
        chosen = str(p.get("autopilot_plan") or "")
        kind, _sep, name = chosen.partition(":")
        try:
            day = autopilot.item_for(p, settings.profile_display(row.profile),
                                     plan_text(("plan", name)) if kind == "plan" and name else None)
        except OSError:                  # the day's script couldn't be written
            return None
        if day is None:
            return None
        self.fill_runs()                 # a day script written just now
        return day if day in self.items else None

    def chain_log_out(self, st: chain.State, key: str) -> None:
        """The game's character out to the login screen, on a bot of its own connection; the
        chain hears back in any case (chain_logged_out)."""
        pid = st.pid

        def work() -> None:
            why: str | None = None
            try:
                from ...engine.bot import Bot
                with AgentLink(pid=pid, timeout=5) as link:
                    if link.send("arm") != "armed":
                        why = _("the game wouldn't take orders")
                    else:
                        b = Bot(link, settings.load_profile(key), self.chain_log, st.stop, clock=self.clock)
                        b.profile_key = key
                        why = logout.log_out(b)
            except Exception as e:      # Stopped, a game lost or frozen meanwhile: said, never lost
                why = str(e) or e.__class__.__name__
            finally:
                wx.CallAfter(self.chain_logged_out, st, why)
        threading.Thread(target=work, name="chain-logout", daemon=True).start()

    def chain_log(self, line: str, speak: bool = False) -> None:
        wx.CallAfter(self.say, line, None, True)      # what a bot reports while it logs out: an event

    def chain_logged_out(self, st: chain.State, why: str | None) -> None:
        if self.chain_state is not st or self.destroyed:
            return
        st.phase = ""
        if why is not None:
            self.cancel_chain(_("The character chain stopped: logging out didn't work ({why})", why=why))
            return
        self.chain_later(st, NEXT_MS)

    # ---------------------------------------------------------------- a run's end
    def chain_run_ended(self, run: Run) -> None:
        """From _done: the run of the chain's current row ended (or its carried-on run did)."""
        st = self.chain_state
        if st is None or st.current is None or not run.in_chain:
            return
        st.pid = run.pid
        completed = run.ended_by_itself and (st.current.do != "gather" or not run.failed)
        end_kind = run.end_kind
        if getattr(run, "crossed_reset", False):
            # the chain began on the day its dungeons left behind: nothing more of it farms, whatever the clock
            st.gather_only = True
            if not run.game_lost and end_kind in ("", "done", "refused"):
                end_kind = "day_over"
        what = chain.after_run(st, run.stop_event.is_set(), completed, run.game_lost, run.drop_spare, end_kind)
        if what == "wait":
            self.chain_note_lost(st, run)      # (a new try of this row carries on from there)
        if what == "wait" and not self.chain_revived(st.current.profile):
            # revive won't open it again (turned off, three times today, an account it doesn't know): the
            # chain goes on, in another game when this one is gone (chain_step)
            st.failed[st.current.profile] = st.failed.get(st.current.profile, 0) + 1
            st.lost_game = not self.chain_player_closed(run.pid, run)
            what = "next"
        st.phase = ""
        if what == "stop":
            # Stop pressed: the player's own answer. Called away, another player in the game, or stuck in a
            # danger zone: by itself
            why = (_("The character chain stopped: {why}", why=run.why) if run.end_kind == "stuck" else
                   _("The character chain stopped: its character was called away, or a player took its game."))
            self.cancel_chain(None if run.stop_event.is_set() else why)
        elif what == "over":
            gathering = [row for row in st.rows if row.do == "gather"]
            if chain.next_row(gathering, chain.done_today(), st.failed) is not None:
                self.chain_later(st, NEXT_MS)
            else:
                self.chain_over(_("The character chain is over: the day's farming is over."))
        elif what == "wait":
            st.waiting = self.clock.time()
            self.say(_("Character chain: waiting for {name}'s game to come back",
                       name=settings.profile_display(st.current.profile)), event=True)
        else:
            self.chain_later(st, NEXT_MS)

    def chain_revived(self, key: str) -> bool:
        """revive (CarryOnMixin) is opening this character's game again, or carrying its run on."""

        queue: list[Any] = list(getattr(self, "carry_queue", []) or [])
        return (any(settings.same_character(str(w[0]), key) for w in queue)
                or any(settings.same_character(k, key) for k in getattr(self, "carry_closing", set[str]()) or ()))

    def chain_tick(self) -> None:
        """The chain's watch: a step that never came is moved on from."""
        st = self.chain_state
        if st is None or self.destroyed:
            return
        now = self.clock.time()
        if st.waiting:
            if st.current is not None and any(settings.same_character(key, st.current.profile)
                                              for key in getattr(self, "carry_held", ())):
                st.waiting = now          # its run waits for the account: the carry-on limits that wait itself
                return
            if now - st.waiting > WAIT_MOST or (st.current is not None and not self.chain_revived(st.current.profile)
                                                 and now - st.waiting > 60):
                again = st.current is not None and self.chain_keeps_place(st.current.profile)
                st.waiting = 0.0
                if st.current is not None:
                    if st.current.do == "gather":
                        self.cancel_carry_on(st.current.profile)
                    elif again:                # (the row's next try carries it on: never started twice)
                        chain_hook(self, "drop_carry", st.current.profile)
                    st.failed[st.current.profile] = st.failed.get(st.current.profile, 0) + 1
                st.lost_game = not self.chain_player_closed(st.pid)    # (its game may never come back)
                st.phase = ""
                self.chain_step()
            return
        if st.phase == "logout" and now - st.since > LOGOUT_MOST:
            self.cancel_chain(_("The character chain stopped: logging out didn't answer"))
        elif st.phase == "run" and st.pid not in self.runs and now - st.since > START_MOST:
            st.phase = ""                # the row's run never showed up, or its end was never heard
            if st.current is not None:
                st.failed[st.current.profile] = st.failed.get(st.current.profile, 0) + 1
            self.chain_step()

    def chain_over(self, why: str | None = None) -> None:
        """Every row done today (or the day's farming over): stay logged in, or close the game."""
        st = self.chain_state
        if st is None:
            return
        done = chain.done_today()
        left = [settings.profile_display(r.profile) for r in st.rows if r.profile not in done]
        if why is None and any(row.do == "gather" for row in st.rows):
            why = (_("The character chain is over: every character is done today.") if not left else
                   _("The character chain is over. These characters did not finish today: {names}",
                     names=", ".join(left)))
        self.cancel_chain(why or (_("The character chain is over: every character has farmed today.") if not left else
                                  _("The character chain is over. These characters couldn't farm today: {names}",
                                    names=", ".join(left))))
        if st.end != "close" or (st.lost_game and self.chain_gone(st)):     # (no game left to close)
            return
        if st.pid in self.runs:          # a bot the player started meanwhile: the game is theirs
            self.say(_("Character chain: the game stays open, a bot is running in it"), event=True)
            return
        try:
            with AgentLink(pid=st.pid, timeout=5) as link:
                link.send("arm")
                link.send("closegame")
            self.say(_("Character chain: the game is closed"), event=True)
        except (AgentError, OSError) as e:
            self.say(_("Character chain: couldn't close the game ({err})", err=e), event=True)
