"""Failures the app deliberately carries on from, and a way for tests to make them fatal.

A best-effort action (a status refresh, a failed scan, an unreadable map) must not stop the app.
Those handlers call carry_on() so the decision is visible in one place. Tests set
UNCLEFARMER_TESTING and the same exception is re-raised instead of disappearing.

Outside the tests carry_on() still leaves one line in the day's log per kind of failure (where it
was and which exception): a report sent to the developer then shows what was quietly carried on
from, and a failure repeating in a loop doesn't fill the log.
"""

from __future__ import annotations

import os
import threading

TESTING_ENV = "UNCLEFARMER_TESTING"

MOST_KINDS = 500          # a `where` built from changing text must not grow the set for ever
_noted: set[tuple[str, str]] = set()      # (where, exception type) already written to the log
_noted_lock = threading.Lock()


def carry_on(exc: BaseException, where: str = "", log: bool = True) -> None:
    """Return to let a best-effort action continue; in tests, re-raise the failure.

    log=False for a caller that says it in its own words (base.note_failure)."""
    if os.environ.get(TESTING_ENV):
        raise exc
    if not log:
        return
    key = (where, type(exc).__name__)
    with _noted_lock:
        if key in _noted or len(_noted) >= MOST_KINDS:
            return
        _noted.add(key)       # before writing: a log that can't be written calls back in here
    try:
        from . import applog
        applog.write("carried on after %s failed: %s: %s" % (where or "an action", type(exc).__name__, exc))
    except Exception:         # a note that can't be written is not worth a second failure
        pass
