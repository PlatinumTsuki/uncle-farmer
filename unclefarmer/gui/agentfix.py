"""Closing the open games for an agent reinstall or an update: a game loads the agent only as it
starts, and holds the agent file open while it runs."""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable, Collection

import wx

from .. import gameinstall, updater
from ..i18n import _
from .mainparts.base import process_instance


def running_pids(folder: str | None = None) -> list[int]:
    """Every running mw.exe, and every other process that has this copy's agent loaded (a game
    started from a renamed exe still writes its agent.<pid>.port, holds the agent jar open and
    logs into agent/run all the time: neither an update nor an agent reinstall may run beside it).
    With a folder (an agent reinstall into it), only the mw.exe running from that folder: a game of
    another copy of Mist World is not touched by it and has no reason to be closed."""
    every = gameinstall.running_games()
    pids = [pid for pid, where in every if not folder or gameinstall.same_folder(where, folder)]
    known = {pid for pid, _where in every}
    return pids + [pid for pid in updater.agent_games() if pid not in known]


STARTING_SECONDS = 60.0     # a game younger than this may not have loaded its agent yet


def game_age(pid: int) -> float | None:
    """Seconds since that process started, or None."""
    stamp = process_instance(pid)       # Windows' creation time: 100 ns since 1601
    return None if stamp is None else time.time() - (stamp / 1e7 - 11644473600)


def unlinked_text(opened: Collection[int] = ()) -> str | None:
    """A start found no game: what to tell of a Mist World that is running without the agent, and what to
    do about it; None when there is none. opened: the games this window opened that are still starting."""
    loose = gameinstall.unlinked_games()
    if not loose:
        return None
    states = {gameinstall.status(folder) for _pid, folder in loose}
    if states & {"missing", "other"}:
        return _("Mist World is running without the agent. Choose File, Settings, Install, then close the game "
                 "and open it again.")
    if "unreadable" in states:
        return unreadable_text()
    ages = [(pid, game_age(pid)) for pid, _folder in loose]
    if any(pid in opened or (age is not None and age < STARTING_SECONDS) for pid, age in ages):
        return _("Mist World is still starting. Try again in a moment.")
    return _("Mist World is running without the agent. Close it and open it again.")


def install_error(e: OSError) -> str:
    """What the player reads of an error from gameinstall.install or uninstall."""
    if isinstance(e, gameinstall.AgentFileMissing):
        return _("The agent file is missing from Uncle Farmer's agent folder.")
    return str(e)


def missing_file_text() -> str:
    """The start's message when this copy has no agent file: what is wrong, and what to do about it."""
    return (_("The agent file is missing from Uncle Farmer's agent folder.") + "\n\n"
            + _("Uncle Farmer can't reach Mist World without it. If an antivirus took the file, restore it; "
                "otherwise download Uncle Farmer again. Then start Uncle Farmer again."))


def settings_error(err: OSError, folder: str) -> str:
    """What to tell the player when the game's options file couldn't be changed. A refusal of access
    (read-only, or open in another program) gets the file's name (the system's own words, in
    Windows' language, don't give it) and what to do about it; any other error is told as it is."""
    if isinstance(err, gameinstall.AgentFileMissing):
        return _("Couldn't change the game's settings: {err}", err=install_error(err))
    reason = err.strerror or err        # str(err) would repeat the file's name, with its backslashes doubled
    if not isinstance(err, PermissionError):
        return _("Couldn't change the game's settings: {err}", err=reason)
    path = os.path.join(folder, gameinstall.VMOPTIONS)
    return _("Couldn't change the game's settings: {err}\n\nThe file is {file}. If it is read-only or another "
             "program has it open, release it and try again.", err=reason, file=path)


def unreadable_text() -> str:
    return _("The game's settings file can't be read right now: another program may have it open, or it isn't a "
             "plain text file. Close the other program and try again.")


def close_then(pids: list[int], then: Callable[[list[int]], None], *, force: bool = False) -> None:
    """Close the games in pids on a worker (gameinstall.close_games: up to half a minute, and the
    window must not freeze meanwhile), then then(left) on the window's thread, left being the
    games that wouldn't close. Only the pids still identified as games when the worker starts are
    closed: the question that led here may have stayed open while a game closed and Windows gave
    its pid to another program. If the closing itself fails, then(pids) is called all the same,
    so the player is told the games are still open instead of nothing happening."""
    def work() -> None:
        try:
            live_games = set(running_pids())
            targets = [pid for pid in pids if pid in live_games]
            if force:       # a pid no longer identified as a game is reported, not assumed closed
                left = [pid for pid in pids if pid not in live_games] + gameinstall.close_games(targets, force=True)
            else:
                left = gameinstall.close_games(targets)
        except Exception:        # a thread that dies here leaves the player's OK without any answer
            logging.getLogger(__name__).exception("closing the games failed")
            left = pids
        try:
            wx.CallAfter(then, left)
        except RuntimeError:            # the app is closing
            pass
    threading.Thread(target=work, daemon=True, name="close games").start()
