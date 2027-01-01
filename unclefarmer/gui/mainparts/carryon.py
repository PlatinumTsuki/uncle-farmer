"""Carrying on the runs that didn't end (engine/resume.py): offered once Uncle Farmer has started,
then each one started in its character's game - a game opened and logged in to when none is, as a
schedule does - and given CARRY_MOST seconds to get going before it is given up."""

from __future__ import annotations

import itertools
from typing import Any

import wx

from ... import gameinstall, settings
from ...engine import chain, lost, resume
from ...engine.runner import Run
from ...i18n import _
from .. import agentfix
from ..carryon import CarryOnDialog
from .base import FrameParts, Item
from .runs import ACCOUNT_MOST, login_wait

CARRY_TICK_MS = 10_000     # how often the runs waiting to carry on are tried again
CARRY_MOST = 300.0         # seconds one may wait for its game before it is given up
OFFER_AFTER_MS = 2_000     # the window settles (its game list read) before the offer
Waiting = tuple[str, dict[str, Any], Item, float]    # (character, saved place, plan or script, since)


def _closing(frame: Any) -> set[str]:
    """The characters whose lost game is being closed before it is opened again (_reopen): not in
    carry_queue yet, and Stop every bot cancels them all the same."""
    keys: set[str] | None = getattr(frame, "carry_closing", None)
    if keys is None:
        keys = set()
        frame.carry_closing = keys
    return keys


def _ours(frame: Any) -> set[str]:
    """The characters whose lost run carries on only in a game this window opened (carry_ours)."""
    ours: set[str] | None = getattr(frame, "carry_ours", None)
    if ours is None:
        ours = set()
        frame.carry_ours = ours
    return ours


def _held(frame: Any) -> dict[str, tuple[float, str]]:
    """{character: (since when, why)} of the runs waiting to carry on while their account is in use."""
    held: dict[str, tuple[float, str]] | None = getattr(frame, "carry_held", None)
    if held is None:
        held = {}
        frame.carry_held = held
    return held


def _say_gone(frame: Any, item: Item, key: str) -> None:
    """A run that would have carried on has no plan or script to carry on with any more: said, where it used to
    be forgotten in silence."""
    frame.say(_("{what} for {name} won't carry on: its {kind} isn't there any more.", what=frame.item_label(item),
                name=settings.profile_display(key), kind=lost.kind_word(item[0])))


def _row_of(run: Run, key: str, item: Item) -> dict[str, Any]:
    """The place a lost run carries on from: the saved one, else its start - with what its Before
    farming list had fixed when it was lost in the middle of it."""
    row = resume.get(key) or {"item": "%s:%s" % item, "text": resume.fingerprint(run.text)}
    # a game opened again that was lost before its list ran still holds the places it was given
    places = run.before_places or (run.resume_row or {}).get("before_places")
    if places and not row.get("before_done"):
        row = {**row, "before_places": places}
    place: Any = getattr(getattr(run, "bot", None), "start_place", None)
    if place and "start" not in row:       # lost before its first save: it still started where it started
        row = {**row, "start": [int(place[0]), int(place[1]), int(place[2]), getattr(run.bot, "start_name", None)]}
    return {**row, **_bag_of(run)}         # (the bag it holds now is newer than the saved one: purchases)


def _bag_of(run: Run) -> dict[str, Any]:
    """The bag the lost run began with (only_this_run), for the run that carries it on: it is the same
    run, so what the first part picked up stays its own. A chain's Gathering keeps no place, but keeps this."""
    bag = resume.bag_row(getattr(run, "bot", None))
    return {} if bag is None else {"bag_start": bag}


class CarryOnMixin(FrameParts):
    carry_queue: list[Waiting]
    carry_timer: wx.Timer | None = None
    carry_ours: set[str]          # characters whose lost run carries on only in a game we opened
    carry_held: dict[str, tuple[float, str]]     # the waits for an account in use (_held)

    def cancel_carry_on(self, key: str | None = None) -> bool:
        """Stop: the runs waiting to carry on (key: that character's only) won't. True if any was."""
        queue: list[Waiting] = getattr(self, "carry_queue", [])
        gone = [w for w in queue if key is None or settings.same_character(w[0], key)
                or settings.is_profile_of(key, w[0])]
        closing = [k for k in _closing(self) if key is None or settings.same_character(k, key)]
        if not gone and not closing:
            return False
        self.carry_queue = [w for w in queue if w not in gone]
        for who, _row, item, _since in gone:
            resume.clear(who)
            _ours(self).discard(who)
            _held(self).pop(who, None)
            self.say(_("{what} for {name} won't carry on.", what=self.item_label(item),
                       name=settings.profile_display(who)))
        for who in closing:                # still being closed: its game won't be opened again
            _closing(self).discard(who)
            resume.clear(who)
            self.say(_("{name}'s game won't be opened again.", name=settings.profile_display(who)))
        return True

    def start_carry_on(self) -> None:
        self.carry_queue = []
        wx.CallLater(OFFER_AFTER_MS, self.offer_carry_on)

    def carry_on_rows(self) -> list[tuple[str, dict[str, Any], Item]]:
        """Today's unfinished runs whose plan or script is still there (the others are forgotten)."""
        out: list[tuple[str, dict[str, Any], Item]] = []
        for key, row in resume.pending():
            item = resume.item_of(row)
            if item is None or item not in self.items:
                resume.clear(key)
                if item is not None:         # the plan or script isn't there any more: said, not forgotten in silence
                    _say_gone(self, item, key)
                continue
            out.append((key, row, item))
        return out

    def offer_carry_on(self) -> None:
        if self.destroyed:
            return
        if self.updating or not self.IsEnabled():
            wx.CallLater(OFFER_AFTER_MS, self.offer_carry_on)
            return
        rows = self.carry_on_rows()
        if not rows:
            return
        lines = [_("{what} for {name}", what=self.item_label(item), name=settings.profile_display(key))
                 for key, _row, item in rows]
        if not CarryOnDialog.carry_on(self, lines, resume.COUNTDOWN):
            for key, _row, _item in rows:
                resume.clear(key)
            self.say(_("The interrupted runs won't carry on."))
            return
        self.carry_on(rows)

    def carry_on(self, rows: list[tuple[str, dict[str, Any], Item]], ours_only: bool = False) -> None:
        """Start these runs where they were, as soon as each one's game is there (ours_only: one
        this window opened, never a game the player has at its login screen). A deferred carry
        waits for the chain to record that it is waiting for the replacement run."""
        now = self.clock.time()
        self.carry_queue += [(key, row, item, now) for key, row, item in rows]
        if ours_only:
            _ours(self).update(key for key, _row, _item in rows)
        if self.carry_timer is None:
            self.carry_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, lambda e: self.carry_tick(), self.carry_timer)
        if not self.carry_timer.IsRunning():
            self.carry_timer.Start(CARRY_TICK_MS)
        if any(item == chain.GATHERING for _key, _row, item in rows):
            wx.CallAfter(self.carry_tick)
        else:
            self.carry_tick()

    def carry_tick(self) -> None:
        if self.destroyed or getattr(self, "updating", False):
            return
        now = self.clock.time()
        left: list[Waiting] = []
        for key, row, item, since in self.carry_queue:
            why = self.carry_one(key, row, item)
            if why is None:
                _ours(self).discard(key)
                continue
            held = _held(self).get(key)
            if held is not None:
                since = now          # the time for its game counts from when the account is free
            if now - (held[0] if held else since) >= (ACCOUNT_MOST if held else CARRY_MOST):
                self.say(_("Couldn't carry on {what} for {name}: {why}", what=self.item_label(item),
                           name=settings.profile_display(key), why=why), event=True)
                resume.clear(key)
                _ours(self).discard(key)
                _held(self).pop(key, None)
                continue
            left.append((key, row, item, since))
        self.carry_queue = left
        if not left and self.carry_timer is not None:
            self.carry_timer.Stop()

    def _account_wait(self, key: str, item: Item) -> str | None:
        """Why this one's character mustn't be logged in yet (its account is in use, as for a schedule), or
        None. Only those asked for before it count among the runs waiting to carry on: two of one account
        never wait for each other. Said once for each reason."""
        queue: list[Waiting] = getattr(self, "carry_queue", [])
        ahead = list(itertools.takewhile(lambda w: w[0] != key, queue))
        why = login_wait(self, key, settings.profile_display(key), queue=ahead)
        held = _held(self)
        if why is None:
            held.pop(key, None)
            return None
        since, said = held.get(key, (self.clock.time(), ""))
        held[key] = (since, why)
        if why != said:
            self.say(_("{what} for {who} is waiting: {why}", what=self.item_label(item),
                       who=settings.profile_display(key), why=why), event=True)
        return why

    def carry_one(self, key: str, row: dict[str, Any], item: Item) -> str | None:
        """Start one where it was: None once it runs, else why it still waits."""
        held = self._account_wait(key, item)           # (before a game is opened for it)
        if held is not None:
            return held
        pid, waiting = self.automatic_login_window(key, ours_only=key in _ours(self))
        if pid is None:
            return waiting or _("{name} isn't logged in to one available game", name=settings.profile_display(key))
        busy = self.runs.get(pid)
        if busy is not None:
            if busy.title == item[1] and settings.same_character(busy.profile or "", key):
                return None              # already going again (started by hand)
            return _("its game is busy with {what}", what=busy.title)
        answer = self.start(pid, item, remote=True, profile=key, resume_row=row)
        run = self.runs.get(pid)
        if run is None or run.title != item[1]:
            return answer or _("it didn't start")
        return None

    # ------------------------------------------------------------ a game lost mid-run
    def revive(self, run: Run) -> None:
        """A plan, script or chain Gathering run lost its game (it closed, froze, or logged our
        character out for good): the game is closed if it is still there, opened again, logged in to, and the
        run carries on where it was - at most resume.RESTARTS_MOST times a game day per character,
        and only with the setting on. Never after Stop or when Uncle Farmer is closing."""
        if self.destroyed or not getattr(run, "game_lost", False) or run.app_closing:
            return
        gather = run.chain_gathering()
        if not (run.keeps_place() or gather):
            return
        # A run can report the lost connection before the intentional kill worker calls Stop.
        if run.stop_event.is_set() or run.pid in self.killing_games:
            resume.clear(run.profile)
            return
        if not self.s.get("restart_lost_games", True) or getattr(run, "login_refused", 0):
            return                # (refused: no login is to be tried, the game opened again or not)
        key = run.profile
        item: Item = (run.kind, run.title)
        if key and not gather and item not in self.items:
            _say_gone(self, item, key)          # its plan or script was deleted meanwhile: said
            return
        if not key or (not gather and (run.script is None and run.resume_row is None)):
            return                # it never got going: nothing to carry on
        name = settings.profile_display(key)
        if not any(settings.same_character(known, key) for known, _email in settings.automatic_login_profiles()):
            self.say(_("{name}'s game was lost, and the bot can't log in to it by itself: log in to it once "
                       "by hand so its account is known.", name=name), event=True)
            return
        if self.back_on_line(run, key):
            # its connection came back while the run was ending (a few minutes without internet):
            # closing it now would only throw that login away - and it is no restart (it was
            # counted as one, and used up the day's RESTARTS_MOST)
            self.say(_("{name}'s game is back on line by itself: carrying on in it",
                       name=settings.profile_display(key)), event=True)
            self.carry_on([(key, _bag_of(run) if gather else _row_of(run, key, item), item)])
            return
        if resume.restarts_today(key) >= resume.RESTARTS_MOST:
            self.say(_("{name}'s game was lost again. It was opened again {n} times today already, so the "
                       "run ends here.", name=name, n=resume.RESTARTS_MOST), event=True)
            resume.clear(key)
            return
        n = resume.note_restart(key)
        row = _bag_of(run) if gather else _row_of(run, key, item)
        self.say(_("{name}'s game was lost: opening it again and carrying on where the run was "
                   "({n} of {most} today). Stop every bot (Ctrl+Shift+S) keeps it closed.",
                   name=name, n=n, most=resume.RESTARTS_MOST), event=True)
        self._reopen(run, key, row, item)

    def back_on_line(self, run: Run, key: str) -> bool:
        """A run lost through the game's connection whose game has that character in its world
        again (logging back in worked as the run was ending). A frozen or closed game is opened
        again whatever it shows."""
        if not getattr(run, "lost_connection", False):
            return False
        self.refresh_games()
        return any(pid == run.pid and name and settings.is_profile_of(name, key)
                   for pid, name, _where in self.games)

    def _reopen(self, run: Run, key: str, row: dict[str, Any], item: Item) -> None:
        """The lost game closed first when it is still running (frozen, or showing a world it lost),
        then the run is carried on: its character's game is opened and logged in to."""
        _closing(self).add(key)        # Stop every bot cancels it while the game is being closed

        def then(_left: list[int]) -> None:
            if self.destroyed or key not in _closing(self):
                return                  # cancelled meanwhile (Stop every bot)
            _closing(self).discard(key)
            self.refresh_games()
            self.carry_on([(key, row, item)], ours_only=True)
        if run.pid in {pid for pid, _folder in gameinstall.running_games()}:
            agentfix.close_then([run.pid], then, force=True)
        else:
            then([])
