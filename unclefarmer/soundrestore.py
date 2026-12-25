"""Restore saved Sound Silencer rules once per game/configuration, off the UI thread.

A game a script is muting (silencer.script_holds) is left alone: the script is master of its mute list until
that script ends, and its end puts the saved list back. A game whose put back failed (silencer.STALE) is given the
saved list again, whatever was noted as applied, until it takes it.
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence

from . import settings, silencer
from .link import AgentLink, _alive  # pyright: ignore[reportPrivateUsage]


TELL_AFTER = 3      # failed tries in a row before the player is told: a game still starting fails the first ones


class SoundRestore:
    def __init__(self, tell: Callable[[int], None] | None = None,
                 tell_put_back: Callable[[int], None] | None = None) -> None:
        """tell(pid) is called, from the worker, once for a game whose saved list still can't be
        applied after TELL_AFTER tries (the player would think the sounds are muted and hear them).
        tell_put_back(pid) says it for a game a script muted whose saved list can't be put back (the
        player would hear sounds missing), tell's words when it is not given."""
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.applied: dict[int, str] = {}
        self.retry: dict[int, float] = {}
        self.failures: dict[int, int] = {}
        self.tell = tell
        self.tell_put_back = tell_put_back

    def sync(self, pids: Sequence[int]) -> None:
        if self.closed.is_set() or not self.lock.acquire(blocking=False):
            return

        def work() -> None:
            try:
                self._pass(pids)
            except (ValueError, RuntimeError, OSError) as error:
                logging.getLogger(__name__).warning("Invalid Sound Silencer settings: %s", error)
            finally:
                self.lock.release()

        threading.Thread(target=work, name="sound-silencer-restore", daemon=True).start()

    def _pass(self, pids: Sequence[int]) -> None:
        """Every game once: what the saved list is now, and which games need it."""
        data = settings.load_app()
        self._forget(pids)
        saved = "sound_silencer" in data
        text, usable = "off", True                  # no list saved: the game has none muted either
        if saved:
            try:
                text = silencer.mute_text(silencer.validate(data["sound_silencer"]))
            except ValueError as error:             # (the games a script muted still hear of it, in _one)
                usable = False
                logging.getLogger(__name__).warning("Invalid Sound Silencer settings: %s", error)
        for pid in pids:
            if self.closed.is_set():
                break
            self._one(pid, text, saved, usable)

    def _forget(self, pids: Sequence[int]) -> None:
        """The notes of games that are no longer in the list (what was applied, the retries, the failures; a
        game that never took the list has no entry in applied). A game still waiting for its saved list to be
        put back (STALE, in the silencer) keeps that waiting note until its process is really gone: a game
        missing from one list may only be slow to answer."""
        for pid in {*self.applied, *self.retry, *self.failures}:
            if pid not in pids:
                self.applied.pop(pid, None)
                self.retry.pop(pid, None)
                self.failures.pop(pid, None)
        for pid in silencer.stale_games():
            if pid not in pids and not _alive(pid):
                silencer.settled(pid)

    def _one(self, pid: int, text: str, saved: bool, usable: bool) -> None:
        """The saved list into one game, when it needs it. text is the saved list's mute text ("off" when
        none is saved), usable whether it could be read as a list (an invalid one is for a game a script
        muted to tell the player of, nothing else)."""
        with silencer.game_turn(pid, wait=False) as taken:
            if not taken or silencer.script_holds(pid):
                return                          # a script is using this game: its end puts the list back
            late = silencer.needs_putting_back(pid)
            if self.retry.get(pid, 0) > time.monotonic():
                return
            if not late and (not usable or self.applied.get(pid) == text):
                return
            try:
                with AgentLink(pid=pid, timeout=2) as link:
                    silencer.apply_saved(link)
            except (ValueError, RuntimeError, OSError) as error:
                self._failed(pid, error, late, quiet=not saved and not late)
                return
            silencer.settled(pid)
            self.applied[pid] = text
            self.retry.pop(pid, None)
            self.failures.pop(pid, None)

    def _failed(self, pid: int, error: Exception, late: bool, quiet: bool) -> None:
        if quiet:
            # no list is saved: this is only a look that nothing is left muted (a game whose run was cut
            # off in the middle of a script). A game that was only slow is asked again a few times, as for
            # any list; one that still can't be asked (an old agent) is no worse than before, so it is let
            # be, and nobody is told of a look.
            self.failures[pid] = self.failures.get(pid, 0) + 1
            if self.failures[pid] < TELL_AFTER:
                self.retry[pid] = time.monotonic() + 5
            else:
                self.applied[pid] = "off"
                self.retry.pop(pid, None)
                self.failures.pop(pid, None)
            return
        if pid not in self.retry:
            logging.getLogger(__name__).warning("Sound Silencer restore: %s", error)
        self.retry[pid] = time.monotonic() + 5
        self.failures[pid] = self.failures.get(pid, 0) + 1
        if self.failures[pid] == TELL_AFTER:
            tell = (self.tell_put_back or self.tell) if late else self.tell
            if tell is not None:
                tell(pid)

    def close(self) -> None:
        self.closed.set()
