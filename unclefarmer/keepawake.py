"""Keep Windows from going to sleep while the bot works: SetThreadExecutionState, asking for the system
only, so the screen may still turn off. Windows keeps the request for the thread that made it and drops
it when that thread ends: one thread asks and takes back, the window's own (gui/mainparts/awake)."""

from __future__ import annotations

import ctypes
from collections.abc import Callable

from . import applog

ES_CONTINUOUS = 0x80000000          # the state stays until the same thread says otherwise
ES_SYSTEM_REQUIRED = 0x00000001     # the computer must not go to sleep by itself


def set_execution_state(flags: int) -> bool:
    """SetThreadExecutionState for the calling thread; False when Windows didn't take it."""
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.SetThreadExecutionState.argtypes = (ctypes.c_uint32,)
        kernel.SetThreadExecutionState.restype = ctypes.c_uint32
        return bool(kernel.SetThreadExecutionState(flags))
    except (AttributeError, OSError):       # not Windows, or a broken call: the app goes on all the same
        return False


class KeepAwake:
    """The request as it stands. want() only calls Windows when the answer changes."""

    def __init__(self, ask: Callable[[int], bool] | None = None) -> None:
        self.ask = ask or set_execution_state
        self.held = False

    def want(self, on: bool) -> None:
        if on == self.held or not self.ask(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)):
            return
        self.held = on
        applog.write("the computer is kept from sleeping while the bot works" if on else
                     "the computer may sleep again")
