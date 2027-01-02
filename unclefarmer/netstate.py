"""Is the computer's internet connection up? Asked of Windows alone (GetNetworkConnectivityHint): nothing is
sent anywhere, no site is tried. It only chooses words: "the internet connection is down" rather than "the
server doesn't answer". Any answer that doesn't say clearly, and a Windows without the function, leave the
words as they are.
"""

from __future__ import annotations

import ctypes

# NL_NETWORK_CONNECTIVITY_LEVEL_HINT
NO_NETWORK, LOCAL_ONLY, INTERNET = 1, 2, 3


class _Hint(ctypes.Structure):
    """NL_NETWORK_CONNECTIVITY_HINT."""
    _fields_ = [("level", ctypes.c_int), ("cost", ctypes.c_int), ("approaching_limit", ctypes.c_ubyte),
                ("over_limit", ctypes.c_ubyte), ("roaming", ctypes.c_ubyte)]


def _level() -> int | None:
    """Windows' own connectivity level, None when it can't be asked (before Windows 10 2004)."""
    try:
        ask = ctypes.windll.iphlpapi.GetNetworkConnectivityHint
        hint = _Hint()
        if ask(ctypes.byref(hint)) != 0:
            return None
    except (AttributeError, OSError):
        return None
    return int(hint.level)


def down() -> bool | None:
    """True: no internet; False: there is; None: Windows doesn't say (a sign-in page, unknown)."""
    level = _level()
    if level in (NO_NETWORK, LOCAL_ONLY):
        return True
    return False if level == INTERNET else None
