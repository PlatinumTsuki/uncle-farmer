"""Carrying on the runs that didn't end (engine/resume.py): offered once Uncle Farmer has started,
then each one started in its character's game - a game opened and logged in to when none is, as a
schedule does - and given CARRY_MOST seconds to get going before it is given up. One whose account stays
in use is waited for longer, and keeps its place when it is given up. A run lost because
our link to its game went silent first looks whether the game answers a new one (a PC that stalled
for a moment): then it carries on in it, and only a game that stays mute is closed and opened again."""

from __future__ import annotations

import itertools
import logging
import threading
import time
from collections.abc import Callable
from typing import Any, cast

import wx

from ... import daily, gameinstall, settings
from ...engine import chain, lost, resume
from ...engine.runner import Run
from ...i18n import _
from ...link import AgentError, AgentLink, character_in
from .. import agentfix
from ..carryon import CarryOnDialog
from .base import FrameParts, Item
from .runs import ACCOUNT_MOST, chain_hook, login_wait

CARRY_TICK_MS = 10_000     # how often the runs waiting to carry on are tried again
CARRY_MOST = 300.0         # seconds one may wait for its game before it is given up
OFFER_AFTER_MS = 2_000     # the window settles (its game list read) before the offer
SILENT_LOOKS = 3           # looks at a game whose link went silent: a PC that stalled may still be slow,
SILENT_TIMEOUT = 10.0      # each waiting this long for its answer (the link's own patience), and a reading
SILENT_GAP = 2.0           # taken in the middle of a change says nothing: this long between two looks
SILENT_AGAIN = 300.0       # a link gone silent again this soon after such a carry-on: the usual lost game
Waiting = tuple[str, dict[str, Any], Item, float]    # (character, saved place, plan or script, since)


def _closing(frame: Any) -> set[str]:
    """The characters whose lost game is being closed before it is opened again (_reopen): not in
    carry_queue yet, and Stop every bot cancels them all the same."""
    keys: set[str] | None = getattr(frame, "carry_closing", None)
    if keys is None:
        keys = set()
        frame.carry_closing = keys
    return keys


def _restarting(frame: Any) -> dict[int, str]:
    """{pid: character} of the games being closed for a script's restart_game: Stop on one keeps it
    closed (_closing holds the character too)."""
    games: dict[int, str] | None = getattr(frame, "carry_restarting", None)
    if games is None:
        games = {}
        frame.carry_restarting = games
    return games


def _closing_items(frame: Any) -> dict[str, Item]:
    """What each character being closed or looked at (_closing) was running."""
    items: dict[str, Item] | None = getattr(frame, "carry_closing_items", None)
    if items is None:
        items = {}
        frame.carry_closing_items = items
    return items


def _forget_place(key: str, item: Item | None) -> None:
    """The place of a run given up or stopped, taken away - never another plan's, kept for a later start
    (_keep_place): a chain's Gathering has none of its own. item None: what it ran isn't known."""
    saved = resume.get(key)
    if saved is not None and (item is None or resume.item_of(saved) in (None, item)):
        resume.clear(key)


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
    saved = resume.get(key)
    if saved is not None and resume.item_of(saved) not in (None, item):
        saved = None            # another plan's place, kept for a later start (_keep_place): not this run's
    row = saved or {"item": "%s:%s" % item, "text": resume.fingerprint(run.text)}
    # a game opened again that was lost before its list ran still holds the places it was given
    places = run.before_places or (run.resume_row or {}).get("before_places")
    if places and not row.get("before_done"):
        row = {**row, "before_places": places}
    place: Any = getattr(getattr(run, "bot", None), "start_place", None)
    if place and "start" not in row:       # lost before its first save: it still started where it started
        row = {**row, "start": [int(place[0]), int(place[1]), int(place[2]), getattr(run.bot, "start_name", None)]}
    # (a run with dungeons lost before its first save: its day is kept all the same)
    marks: Any = getattr(run, "day_marks", None)
    if marks is not None:
        row = {**row, **marks()}
    return {**row, **_bag_of(run)}         # (the bag it holds now is newer than the saved one: purchases)


def _bag_of(run: Run) -> dict[str, Any]:
    """The bag the lost run began with (only_this_run), for the run that carries it on: it is the same
    run, so what the first part picked up stays its own. A chain's Gathering keeps no place, but keeps this."""
    bag = resume.bag_row(getattr(run, "bot", None))
    return {} if bag is None else {"bag_start": bag}


def _keep_place(key: str, row: dict[str, Any], item: Item) -> bool:
    """The place of a plan or script given up because its account stayed in use stays in the file, for the
    next start of Uncle Farmer to offer again (one lost before its first save has none there yet). False
    when it won't be offered: another run of the character has written its own place since, or the game
    day has changed (resume.pending)."""
    saved = resume.get(key)
    if row.get("text") and (saved is None or saved.get("saved") == row.get("saved")):
        resume.save(key, row)
        saved = resume.get(key)
    return saved is not None and resume.item_of(saved) == item and saved.get("day") == daily.game_day()


def _give_up(frame: Any, key: str, row: dict[str, Any], item: Item, why: str, busy: bool) -> None:
    """A run that waited too long to carry on: said, and forgotten - but a plan or script keeps its place
    when it waited all that time for its account (busy), or when it is a row of the character chain that
    the chain will try again (it carries on from there then)."""
    what, name = frame.item_label(item), settings.profile_display(key)
    saves = item[0] in ("plan", "script")               # (a chain's Gathering keeps no place)
    chained = saves and bool(chain_hook(frame, "chain_keeps_place", key, busy))
    keeps = chained or (saves and busy)
    if keeps and _keep_place(key, row, item):
        if chained and not busy:                        # (kept for the chain's new try alone)
            chain_hook(frame, "chain_kept_place", key)
        if chained:
            frame.say(_("Couldn't carry on {what} for {name}: {why}. Its place is kept: the character chain "
                        "carries on from there at its next try.", what=what, name=name, why=why), event=True)
        else:
            frame.say(_("Couldn't carry on {what} for {name}: {why}. Its place is kept: Uncle Farmer offers it "
                        "again at its next start today.", what=what, name=name, why=why), event=True)
    else:
        frame.say(_("Couldn't carry on {what} for {name}: {why}", what=what, name=name, why=why), event=True)
    if not keeps:
        _forget_place(key, item)
    if busy:
        chain_hook(frame, "chain_account_busy", key, why)      # (a chain's row: put off to its end)


def _looking(frame: Any) -> dict[int, str]:
    """{pid: character} of the games whose silent link is being looked at."""
    looking: dict[int, str] | None = getattr(frame, "carry_looking", None)
    if looking is None:
        looking = {}
        frame.carry_looking = looking
    return looking


def _back_into(frame: Any) -> dict[str, int]:
    """{character: pid} of the silent games that answered again: their runs go back into them, not into
    whatever the games list finds (a slow PC can leave the game out of one reading of the list, and a
    second game would be opened for a character that is still in the first)."""
    back: dict[str, int] | None = getattr(frame, "carry_back", None)
    if back is None:
        back = {}
        frame.carry_back = back
    return back


def _went_silent(frame: Any) -> dict[str, float]:
    """{character: when} its run was last carried on in a game whose link had gone silent."""
    went: dict[str, float] | None = getattr(frame, "carry_silent", None)
    if went is None:
        went = {}
        frame.carry_silent = went
    return went


def _worth_a_look(frame: Any, run: Run, key: str) -> bool:
    """Is the lost run's game worth a new link before it is closed? Our own link to it went silent, its
    program still runs, and it wasn't carried on that way a moment ago (a link that goes silent again and
    again is no passing stall: the game is closed and opened again, as any lost one)."""
    if not getattr(run, "link_silent", False):
        return False
    if run.pid not in {pid for pid, _folder in gameinstall.running_games()}:
        return False
    before = _went_silent(frame).get(key)
    return before is None or frame.clock.time() - before >= SILENT_AGAIN


def _answers_as(run: Run, key: str) -> bool:
    """On a worker: does the run's game answer a new link, with its character in it? The game's speech,
    which the run could not give back over its broken link, is given back then."""
    for look in range(SILENT_LOOKS):
        if look:
            time.sleep(SILENT_GAP)
        answered, who = character_in(run.pid, timeout=SILENT_TIMEOUT)
        if answered:
            there = bool(who) and settings.is_profile_of(who, key)
            if there:
                _speak_again(run)
            return there
    return False


def _speak_again(run: Run) -> None:
    """The game's own speech back, as the end of a run does (runner._let_go): the next run mutes it again."""
    if not run.muted or run.speech_choice == "off" or run.speech_mode_now() == "always":
        return
    try:
        with AgentLink(pid=run.pid, timeout=SILENT_TIMEOUT) as link:
            link.send("speech on")
    except (AgentError, OSError):
        logging.getLogger(__name__).warning("the game's speech couldn't be given back", exc_info=True)


def _on_worker(look: Callable[[], bool], then: Callable[[bool], None]) -> None:
    """look() on a worker (a mute game takes long to say nothing), then then(answer) on the window's thread."""
    def work() -> None:
        try:
            there = look()
        except Exception:       # a thread that dies here leaves the lost run neither carried on nor reopened
            logging.getLogger(__name__).exception("looking at a silent game failed")
            there = False
        try:
            wx.CallAfter(then, there)
        except RuntimeError:            # the app is closing
            pass
    threading.Thread(target=work, daemon=True, name="look at a silent game").start()


def forget_look(frame: Any, pid: int) -> None:
    """The player ends that game's program while its silent link is being looked at, or while it is closing
    for restart_game: as for a running bot's game closed that way, its run isn't carried on, and the game
    isn't opened again."""
    key = _looking(frame).pop(pid, None) or _restarting(frame).pop(pid, None)
    if key is None or key not in _closing(frame):
        return
    _closing(frame).discard(key)
    _forget_place(key, _closing_items(frame).pop(key, None))
    frame.say(_("{name}'s game won't be opened again.", name=settings.profile_display(key)))


def _open_again(frame: Any, run: Run, key: str, item: Item) -> None:
    """The lost game closed and opened again, and the run carried on in it: one of the day's restarts."""
    name = settings.profile_display(key)
    if resume.restarts_today(key) >= resume.RESTARTS_MOST:
        frame.say(_("{name}'s game was lost again. It was opened again {n} times today already, so the "
                    "run ends here.", name=name, n=resume.RESTARTS_MOST), event=True)
        if (item[0] in ("plan", "script") and getattr(run, "in_chain", False)
                and chain_hook(frame, "chain_keeps_place", key)):
            if _keep_place(key, _row_of(run, key, item), item):     # (the chain tries its row again, from there)
                chain_hook(frame, "chain_kept_place", key)
        else:
            _forget_place(key, item)
        return
    n = resume.note_restart(key)
    row = _bag_of(run) if run.chain_gathering() else _row_of(run, key, item)
    frame.say(_("{name}'s game was lost: opening it again and carrying on where the run was "
                "({n} of {most} today). Stop every bot (Ctrl+Shift+S) keeps it closed.",
                name=name, n=n, most=resume.RESTARTS_MOST), event=True)
    frame._reopen(run, key, row, item)


class CarryOnMixin(FrameParts):
    carry_queue: list[Waiting]
    carry_timer: wx.Timer | None = None
    carry_ours: set[str]          # characters whose lost run carries on only in a game we opened
    carry_held: dict[str, tuple[float, str]]     # the waits for an account in use (_held)

    def looking_at_game(self, pid: int) -> bool:
        """The silent link of that game's lost run is being looked at (_look_at_silent_game)."""
        return pid in _looking(self)

    def cancel_silent_look(self, pid: int) -> bool:
        """Stop on a game whose silent link is being looked at: that character's lost run won't carry on."""
        key = _looking(self).get(pid)
        return key is not None and self.cancel_carry_on(key)

    def restarting_game(self, pid: int) -> bool:
        """That game is being closed for a script's restart_game."""
        return _restarting(self).get(pid) in _closing(self)

    def cancel_restart(self, pid: int) -> bool:
        """Stop on a game being closed for restart_game: it stays closed."""
        key = _restarting(self).pop(pid, None)
        return key is not None and key in _closing(self) and self.cancel_carry_on(key)

    def drop_silent_look(self, pid: int, character: str | None) -> None:
        """A run is starting in that game, or for that character, while its silent link is looked at: the
        player has taken it over, so the lost run is dropped - nothing queued, cleared or said."""
        looking = _looking(self)
        for game, key in list(looking.items()):
            if game == pid or (character and settings.same_character(character, key)):
                del looking[game]
                _closing(self).discard(key)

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
            _forget_place(who, item)
            _ours(self).discard(who)
            _held(self).pop(who, None)
            _back_into(self).pop(who, None)
            self.say(_("{what} for {name} won't carry on.", what=self.item_label(item),
                       name=settings.profile_display(who)))
        for game, who in list(_looking(self).items()):
            if who in closing:
                del _looking(self)[game]
        for who in closing:                # still being closed: its game won't be opened again
            _closing(self).discard(who)
            _forget_place(who, _closing_items(self).pop(who, None))
            self.say(_("{name}'s game won't be opened again.", name=settings.profile_display(who)))
        return True

    def drop_carry(self, key: str) -> None:
        """The character chain gave up waiting for this lost plan or script and will try its row again: no
        carry-on of it is left, which would start it a second time. Its place stays, written when it isn't
        there yet."""
        queue: list[Waiting] = getattr(self, "carry_queue", [])
        gone = [w for w in queue if settings.same_character(w[0], key) and w[2][0] in ("plan", "script")]
        self.carry_queue = [w for w in queue if w not in gone]
        for who, row, item, _since in gone:
            if _keep_place(who, row, item):
                chain_hook(self, "chain_kept_place", who)
            _ours(self).discard(who)
            _held(self).pop(who, None)
            _back_into(self).pop(who, None)
        for who in [k for k in _closing(self) if settings.same_character(k, key)]:
            _closing(self).discard(who)
            item = _closing_items(self).pop(who, None)
            if item is not None and resume.item_of(resume.get(who) or {}) == item:
                chain_hook(self, "chain_kept_place", who)      # (the place the lost run's end kept)
        for game, who in list(_looking(self).items()):
            if settings.same_character(who, key):
                del _looking(self)[game]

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
                _give_up(self, key, row, item, why, held is not None)
                _ours(self).discard(key)
                _held(self).pop(key, None)
                _back_into(self).pop(key, None)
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
        back = _back_into(self).get(key)               # (the game that answered again, until it runs there)
        if back is not None and back not in self.runs and back in {p for p, _f in gameinstall.running_games()}:
            pid, waiting = back, ""
        else:
            pid, waiting = self.automatic_login_window(key, ours_only=key in _ours(self))
        if pid is None:
            return waiting or _("{name} isn't logged in to one available game", name=settings.profile_display(key))
        busy = self.runs.get(pid)
        if busy is not None:
            if busy.title == item[1] and settings.same_character(busy.profile or "", key):
                _back_into(self).pop(key, None)
                return None              # already going again (started by hand)
            return _("its game is busy with {what}", what=busy.title)
        raw: Any = row.get("schedule")        # restart_game of a scheduled run: still that occurrence's
        mark = cast("list[Any]", raw) if isinstance(raw, list) else []
        scheduled: dict[str, Any] = {"schedule_mark": (str(mark[0]), str(mark[1]))} if len(mark) == 2 else {}
        answer = self.start(pid, item, remote=True, profile=key, resume_row=row, **scheduled)
        run = self.runs.get(pid)
        if run is None or run.title != item[1]:
            return answer or _("it didn't start")
        _back_into(self).pop(key, None)
        return None

    # ------------------------------------------------------------ a game lost mid-run
    def revive(self, run: Run) -> None:
        """A plan, script or chain Gathering run lost its game (it closed, froze, or logged our
        character out for good): the game is closed if it is still there, opened again, logged in to, and the
        run carries on where it was - at most resume.RESTARTS_MOST times a game day per character,
        and only with the setting on. A game that is back on line by itself, or answers again after our link
        to it went silent, is carried on in as it is, and counts for none of those. Never after Stop or when
        Uncle Farmer is closing. A script's restart_game (run.restart_asked) is not a lost game: its own
        way (_restart_for_script), counted by its own limit."""
        if getattr(run, "restart_asked", False):
            self._restart_for_script(run)
            return
        if self.destroyed or not getattr(run, "game_lost", False) or run.app_closing:
            return
        gather = run.chain_gathering()
        if not (run.keeps_place() or gather):
            return
        # A run can report the lost connection before the intentional kill worker calls Stop.
        if run.stop_event.is_set() or run.pid in self.killing_games:
            if run.profile:
                _forget_place(run.profile, (run.kind, run.title))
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
        if _worth_a_look(self, run, key):
            self._look_at_silent_game(run, key, item)
            return
        _open_again(self, run, key, item)

    def _restart_for_script(self, run: Run) -> None:
        """A script's restart_game: its game is closed as by its close button, a game is opened and
        logged in to, and the script starts again from its first line. Stop on it, or Stop every bot,
        keeps it closed, and Uncle Farmer closing leaves the place for its next start."""
        key, row = run.profile, run.restart_row
        item: Item = (run.kind, run.title)
        if self.destroyed or run.app_closing:
            return
        if not key or row is None or run.stop_event.is_set() or run.pid in self.killing_games:
            if key:
                _forget_place(key, item)
            return
        name = settings.profile_display(key)
        if item not in self.items:
            _say_gone(self, item, key)
            _forget_place(key, item)
            return
        count, most = run.restart_count
        self.say(_("{name}: closing the game and opening it again, as the script asked ({n} of {most} today). "
                   "Stop every bot (Ctrl+Shift+S) keeps it closed.", name=name, n=count, most=most), event=True)
        _closing(self).add(key)        # Stop and Stop every bot cancel it while the game is being closed
        _closing_items(self)[key] = item
        _restarting(self)[run.pid] = key
        chain_hook(self, "update_buttons")                  # (Stop is for this too)

        def then(left: list[int]) -> None:
            _restarting(self).pop(run.pid, None)
            if self.destroyed or key not in _closing(self):
                return                  # cancelled meanwhile (Stop, or Stop every bot)
            _closing(self).discard(key)
            chain_hook(self, "update_buttons")
            if run.pid in left:
                _forget_place(key, item)
                self.say(_("{name}'s game wouldn't close, so {what} isn't started again.", name=name,
                           what=self.item_label(item)), event=True)
                return
            self.refresh_games()
            self.carry_on([(key, row, item)], ours_only=True)
        if run.pid in {pid for pid, _folder in gameinstall.running_games()}:
            agentfix.close_then([run.pid], then)
        else:
            then([])

    def _look_at_silent_game(self, run: Run, key: str, item: Item) -> None:
        """Our link to this run's game went silent: before the game is closed, a new one is tried. The
        character there again: the run carries on in it, not counted among the day's restarts; else it
        goes the way of any lost game. Said, as it takes up to half a minute; Stop cancels it, and a run
        the player starts there meanwhile takes the game over (drop_silent_look)."""
        _closing(self).add(key)         # waiting like one being closed: Stop every bot cancels it, a chain waits
        _closing_items(self)[key] = item
        _looking(self)[run.pid] = key
        self.say(_("{name}'s game stopped answering: looking whether it answers again",
                   name=settings.profile_display(key)), event=True)
        chain_hook(self, "update_buttons")                  # (Stop is for this too)

        def then(there: bool) -> None:
            if _looking(self).get(run.pid) != key:
                return                  # cancelled, or taken over by a run of the player's
            del _looking(self)[run.pid]
            if self.destroyed or key not in _closing(self):
                return
            _closing(self).discard(key)
            chain_hook(self, "update_buttons")
            if run.pid in self.runs or any(r.profile and settings.same_character(r.profile, key)
                                           for r in self.runs.values()):
                return                  # (a run there, or for this character: never closed under it)
            if not there:
                _open_again(self, run, key, item)
                return
            _went_silent(self)[key] = self.clock.time()
            _back_into(self)[key] = run.pid
            self.say(_("{name}'s game answers again: carrying on in it", name=settings.profile_display(key)),
                     event=True)
            row = _bag_of(run) if run.chain_gathering() else _row_of(run, key, item)
            self.carry_on([(key, row, item)], ours_only=True)
        _on_worker(lambda: _answers_as(run, key), then)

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
        _closing_items(self)[key] = item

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
