"""Closing the open games for an agent reinstall or an update: a game loads the agent only as it
starts, and holds the agent file open while it runs."""

from __future__ import annotations

import threading
from collections.abc import Callable

import wx

from .. import gameinstall, updater
from ..errors import carry_on
from ..i18n import _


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


def install_error(e: OSError) -> str:
    """What the player reads of an error from gameinstall.install or uninstall."""
    if isinstance(e, gameinstall.AgentFileMissing):
        return _("The agent file is missing from Uncle Farmer's agent folder.")
    return str(e)


def close_then(pids: list[int], then: Callable[[list[int]], None], *, force: bool = False) -> None:
    """Close the games in pids on a worker (gameinstall.close_games: up to half a minute, and the
    window must not freeze meanwhile), then then(left) on the window's thread, left being the
    games that wouldn't close. Force only ends requested PIDs still identified as games."""
    def work() -> None:
        if force:
            try:
                live_games = set(running_pids())
                targets = [pid for pid in pids if pid in live_games]
                left = [pid for pid in pids if pid not in live_games] + gameinstall.close_games(targets, force=True)
            except OSError as e:
                carry_on(e, "ending a game process")
                left = pids
        else:
            left = gameinstall.close_games(pids)
        try:
            wx.CallAfter(then, left)
        except RuntimeError:            # the app is closing
            pass
    threading.Thread(target=work, daemon=True, name="close games").start()
