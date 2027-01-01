"""Looked at by __main__ before anything of the app is read or written: the built Uncle Farmer run from a
temporary folder (all of it unpacked there from a zip file: what it saves there is lost, so the app closes)
or from a folder it can't write in (it says so and goes on). Explorer's zip folder unpacks only the program
that is opened, which then can't even start (Windows names the missing DLL): that case can't be caught from
here. What to tell the player, in their language: that of the settings.json already there, else Windows'
own. Nothing of the app is imported here: importing paths makes the app's folders."""

from __future__ import annotations

import contextlib
import ctypes
import gettext
import json
import locale
import os
import sys
from collections.abc import Callable
from typing import Any, cast

DOMAIN = "unclefarmer"     # the catalogs' name (i18n.DOMAIN, which can't be imported before this)


def app_folder() -> str | None:
    """The built copy's folder, as paths.app_folder has it; None from the source, which a developer runs
    from wherever they like."""
    if "__compiled__" in globals() or getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return None


def _full(path: str) -> str:
    """The long, real name of a folder, for comparing: TEMP is often given by its short 8.3 name."""
    return os.path.normcase(os.path.realpath(path))


def temporary(folder: str) -> bool:
    """Is the folder in one of Windows' temporary folders? Where an archive program unpacks what is opened
    from inside a zip, to be deleted later."""
    roots = [os.environ.get("TEMP"), os.environ.get("TMP")]
    local, system = os.environ.get("LOCALAPPDATA"), os.environ.get("SystemRoot")
    roots += [os.path.join(local, "Temp") if local else None, os.path.join(system, "Temp") if system else None]
    here = _full(folder)
    for root in roots:
        if not root:
            continue
        top = _full(root)
        if os.path.dirname(top) == top:         # a whole drive set as TEMP is no temporary folder
            continue
        if here == top or here.startswith(top + os.sep):
            return True
    return False


def writable(folder: str) -> bool:
    """Can a file be made in the folder? Tried, as Windows' permission flags don't say."""
    probe = os.path.join(folder, ".write-test-%d" % os.getpid())
    try:
        os.close(os.open(probe, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        return True                 # one left by an earlier start: a file was made here
    except OSError:
        return False
    with contextlib.suppress(OSError):
        os.remove(probe)
    return True


def _windows_language() -> str:
    try:
        return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "en")
    except (AttributeError, OSError):
        return "en"


def _language(folder: str) -> str:
    """The language the player chose (settings.json, read only), else Windows' own."""
    try:
        with open(os.path.join(folder, "settings.json"), encoding="utf-8-sig") as f:
            chosen: Any = json.load(f)
        if isinstance(chosen, dict):
            code = cast("dict[str, Any]", chosen).get("language")
            if isinstance(code, str) and code:
                return code
    except (OSError, ValueError):
        pass
    return _windows_language()


def _translator(folder: str) -> Callable[[str], str]:
    code = _language(folder)
    if code.split("_")[0] == "en":
        return gettext.NullTranslations().gettext
    try:
        return gettext.translation(DOMAIN, os.path.join(folder, "lang"), languages=[code], fallback=True).gettext
    except Exception:       # a damaged catalog: English, not a start that fails
        return gettext.NullTranslations().gettext


def warning(folder: str | None = None) -> tuple[str, bool] | None:
    """What is wrong with the folder the app runs from, to tell the player, and whether the app is to
    close once they are told (a temporary folder); None when nothing is."""
    folder = folder or app_folder()
    if folder is None:
        return None
    temp = temporary(folder)
    if not temp and writable(folder):
        return None
    _ = _translator(folder)
    if temp:
        # (the second sentence is a string of its own: the first keeps its translations)
        text = "%s %s" % (_("Uncle Farmer was started from a temporary folder, as when it is opened from inside "
                            "a zip file: your settings, characters and plans would be lost, so it will now close. "
                            "Extract the whole zip file into a folder of your own, for example in Documents, and "
                            "start Uncle Farmer from there."),
                          _("If you have already used it from the temporary folder named below, also copy the "
                            "settings.json file and the profiles, plans and scripts folders from there into the "
                            "new folder."))
    else:
        text = _("Uncle Farmer can't write in its own folder, so it can't keep your settings and may not "
                 "start. Move the whole Uncle Farmer folder into a folder of your own, for example in "
                 "Documents, and start it from there.")
    return "%s\n\n%s" % (text, folder), temp
