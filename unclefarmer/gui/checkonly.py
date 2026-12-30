"""A tool window with Save, Check only and Start. Check only writes nothing to the character's
profile: the job reads what the window shows for that once (engine/runner.py, for_now). The window
shows the same again when it is reopened, until Uncle Farmer is closed, so that Save or Start can
still keep it.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any, cast

import wx

from .. import settings
from ..engine import chores
from .common import Dialog, save_file

CHECK = wx.ID_HIGHEST + 101
START = wx.ID_HIGHEST + 102

# (window, character) -> {profile key: (as saved when it was checked, as checked)}
Kept = dict[tuple[str, str], dict[str, tuple[Any, Any]]]

# A setting two windows save (Daily chores and Hunting bounties): an entry never saved yet counts as
# its default, which the other window's Save writes
DEFAULTS_OF: dict[str, Mapping[str, Any]] = {"chores": chores.DEFAULTS}


def put_back(saved: Any, was: Any, checked: Any, defaults: Mapping[str, Any]) -> Any:
    """What a window shows for a setting checked and not saved: the checked value where the profile
    still holds what it did then, else what was saved since. A setting made of entries is looked at
    entry by entry: another window may have saved its own entries meanwhile."""
    kept: Any = saved
    values: tuple[object, ...] = (saved, was, checked)
    if not (isinstance(values[2], dict) and all(v is None or isinstance(v, dict) for v in values[:2])):
        return copy.deepcopy(cast(object, checked)) if kept == was else kept
    held = cast("dict[str, Any]", values[0] or {})
    wanted = cast("dict[str, Any]", values[2])
    old = cast("dict[str, Any]", values[1] or {})
    before, now = {**defaults, **old}, {**defaults, **held}
    out = dict(held)
    nothing = object()
    for name in {**before, **wanted}:
        if now.get(name, nothing) != before.get(name, nothing):
            continue                                        # saved since: that stands
        if name not in wanted:
            if name in old:
                out.pop(name, None)                         # an entry the window dropped
        elif name not in before or wanted[name] != before[name]:
            out[name] = copy.deepcopy(wanted[name])         # an entry the check changed
    return kept if out == held else out


class ToolWindow(Dialog):
    """A window of the Tools menu that has a Check only."""

    for_now: dict[str, Any] | None = None     # what Check only used and didn't save: for its job
    character: str                            # whose settings these are (their profile's key)
    _checked: Kept

    def load_settings(self, parent: wx.Window | None, character: str) -> dict[str, Any]:
        """The character's profile, with what this window last checked and didn't save put back -
        not where the saved value has changed since (put_back)."""
        # kept on the main window, so it goes when Uncle Farmer closes
        self._checked = {} if parent is None else cast(Kept, vars(parent).setdefault("checked_unsaved", {}))
        self.character = character
        p = settings.load_profile(character)
        for key, (was, value) in self._checked.get(self._whose(), {}).items():
            got = put_back(p.get(key), was, value, DEFAULTS_OF.get(key, {}))
            if got != p.get(key):
                p[key] = got
        return p

    def close_window(self, code: int, p: dict[str, Any]) -> bool:
        """Save, Check only or Start was pressed with p filled in: kept (keep_settings), then closed."""
        if not self.keep_settings(code, p):
            return False
        self.EndModal(code)
        return True

    def keep_settings(self, code: int, p: dict[str, Any]) -> bool:
        """Check only writes nothing; Save and Start write p. False when it couldn't be saved (said),
        and the window stays open."""
        if code == CHECK:
            changes = settings.unsaved_changes(p)
            self._checked[self._whose()] = changes
            self.for_now = {key: value for key, (_was, value) in changes.items()}
        elif not save_file(self, settings.save_profile, self.character, p):
            return False
        else:
            self.forget()
        return True

    def forget(self) -> None:
        """Cancel, Save and Start: nothing checked is put back any more."""
        self._checked.pop(self._whose(), None)

    def _whose(self) -> tuple[str, str]:
        return type(self).__name__, self.character
