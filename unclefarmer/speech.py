"""Speaks important events through NVDA, when NVDA is running.

Uses NV Access's nvdaControllerClient64.dll (LGPL 2.1, part of NVDA's controller client), which sits
beside the exe. Without NVDA, or without the DLL, speaking does nothing.
"""

from __future__ import annotations

import ctypes
import os
import threading

from . import paths

_dll = None
_tried = False
_lock = threading.Lock()
answers: int = 0    # how many times answer() was asked for something: a caller can tell whether a handler already said what it did


def _load():
    """The controller DLL, loaded once. A second thread arriving while the first is still loading
    waits for it, rather than finding nothing and losing its line."""
    global _dll, _tried
    with _lock:
        if not _tried:
            path = os.path.join(paths.APP, "nvdaControllerClient64.dll")
            if os.path.exists(path):
                try:
                    _dll = ctypes.windll.LoadLibrary(path)
                except (OSError, AttributeError):       # (AttributeError: no windll off Windows)
                    _dll = None
            _tried = True
    return _dll


def answer(text: str, interrupt: bool = False) -> bool:
    """Say what the player's own action just did ("X moved to Y"), as opposed to a line the bot, the chat or a
    finished job says on its own, which arrives at any time (a window's confirmation question keeps the
    window's events going). The list keys count the answers a handler gave: one that already said what it did
    is not told again, and one that didn't is, whatever else was spoken meanwhile."""
    answered()
    return speak(text, interrupt)


def answered() -> None:
    """Count an answer that was given some other way than by speech: a box the screen reader reads when it opens
    (a box is the safe way to say a long result: a line spoken as it closes is cut by the focus moving). The
    list keys then add nothing to it."""
    global answers
    answers += 1


def speak(text: str, interrupt: bool = False) -> bool:
    dll = _load()
    if not dll:
        return False
    try:
        if dll.nvdaController_testIfRunning() != 0:
            return False
        if interrupt:
            dll.nvdaController_cancelSpeech()
        return dll.nvdaController_speakText(ctypes.c_wchar_p(text)) == 0
    except OSError:
        return False


def cancel() -> bool:
    """Cut off what NVDA is saying and has queued, for a line that follows a change of focus: NVDA reads the
    row that took the focus, and the line would be cut off by it, or come after it. True if NVDA was told."""
    dll = _load()
    if not dll:
        return False
    try:
        if dll.nvdaController_testIfRunning() != 0:
            return False
        dll.nvdaController_cancelSpeech()
        return True
    except OSError:
        return False
