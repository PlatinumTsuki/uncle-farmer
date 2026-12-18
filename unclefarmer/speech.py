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
