"""How the daily chores behave around a run: the tries a chore that can't finish gets at the start of
plans and scripts (STARTS_MOST a game day), what a chore's words mean for the run that asked for it
(Note), and the day's stop time, which lets chores under way finish (at most LATE_MOST past it)."""

from __future__ import annotations

import contextlib
from collections.abc import Generator
from typing import TYPE_CHECKING

from ..i18n import _
from .botparts.base import DayOver, Respawned

if TYPE_CHECKING:
    from .bot import Bot

STARTS_MOST = 3          # tries a game day a chore that can't finish gets at the start of plans and scripts
LATE_MOST = 30 * 60      # chores under way at the stop time are stopped this long past it


class Note(str):
    """What a chore says, with how the run reads it. problem: something went wrong (a menu that didn't
    come, a refusal, what couldn't be confirmed), which a "Must succeed" chores step fails on; nothing
    to do is no problem. tried: False when a chore left unfinished didn't really try (nothing was
    walked to, or it did get something done), so it isn't one of the day's tries at the start of a
    run."""

    problem: bool
    tried: bool

    def __new__(cls, text: str, problem: bool = False, tried: bool = True) -> Note:
        note = super().__new__(cls, text)
        note.problem, note.tried = problem, tried
        return note


def problem(text: str) -> Note:
    return Note(text, problem=True)


def untried(text: str, wrong: bool = False) -> Note:
    return Note(text, problem=wrong, tried=False)


@contextlib.contextmanager
def past_the_stop(b: Bot) -> Generator[None]:
    """The day's stop time falling while chores are under way waits for them to finish, and then
    ends the run there, without farming (DayOver). Chores still going LATE_MOST past it are stopped
    all the same, and that is said. A stop time already passed or already spent is left as it is,
    unless these are chores a death cut short, going on."""
    due = float(getattr(b, "daily_stop_at", 0.0) or 0.0)
    going_on = bool(due) and getattr(b, "chores_cut", 0.0) == due
    b.chores_cut = 0.0
    if not due or getattr(b, "daily_done", False) or (b.clock.time() >= due and not going_on):
        yield
        return
    b.daily_stop_at = due + LATE_MOST
    try:
        yield
    except Respawned:
        b.chores_cut = due
        raise
    except DayOver:
        b.log(_("the chores were still going {n} minutes after the day's stop time - stopping anyway",
                n=LATE_MOST // 60), speak=True)
        raise
    finally:
        b.daily_stop_at = due
    if b.clock.time() >= due:
        b.check()            # the stop time passed meanwhile: DayOver, no farming
