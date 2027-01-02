"""The main window's keyboard shortcuts (unclefarmer/shortcuts.py): its menus' accelerators, the
Windows hotkeys that work from anywhere, and the commands made for keys alone - the next or the
previous game, its status, its window.

A key that works from anywhere acts on the game in front when that is one of ours: the Games list
selects it first, so the next key (and the bot's own window) go on with the same game. From any other
program it acts on the game selected in the list. The commands about the selected game (the next or
the previous one, its status, its window) leave the selection alone: from inside a game, the next
game, then the next again, goes round the list as it does in the bot's window (a player found the
next one always came back to the game in front).

A key that works in the games only (IN_GAMES) is an accelerator in the bot's window and a hotkey held
only while one of our games is in front (follow_front_keys, four times a second): in any other
program the key does what it always did. A command that opens a window brings Uncle Farmer
to the front first, and waits while one of its windows is open (a hotkey still reaches the main
window behind a modal one).
"""

from __future__ import annotations

import ctypes
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import wx

from ... import shortcuts, speech
from ...i18n import _
from ..common import select_row, shortcut_label
from .base import FrameParts, foreground_pid, foreground_window, process_instance

Handler = Callable[[Any], object]
HOTKEY_BASE = 0xBF01            # Pause and Shift+Pause kept their old ids (the first two actions)
SELECTED_GAME = ("game_next", "game_previous", "game_status", "game_show")   # about the selected game
MOD_NOREPEAT = 0x4000
SW_RESTORE = 9
_BASE_FOREGROUND_PID = foreground_pid
_BASE_FOREGROUND_WINDOW = foreground_window


@dataclass(frozen=True)
class ForegroundFocus:
    """Foreground window identity captured for scoped shortcut verification."""

    pid: int
    hwnd: int | None = None
    instance: int | None = None


def key_held(vk: int) -> bool:
    """Whether virtual key vk is physically down right now."""
    if sys.platform != "win32" or vk <= 0:
        return False
    return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)


def foreground_focus() -> ForegroundFocus | None:
    """Current foreground PID, visible window handle, and process instance."""
    pid = foreground_pid()
    if pid is None:
        return None
    win = foreground_window()
    hwnd: int | None = None
    if win is not None and win[1] == pid:
        hwnd = win[0]
    elif foreground_window is not _BASE_FOREGROUND_WINDOW or foreground_pid is _BASE_FOREGROUND_PID:
        if sys.platform == "win32" or foreground_window is not _BASE_FOREGROUND_WINDOW:
            return None
    return ForegroundFocus(pid=pid, hwnd=hwnd, instance=process_instance(pid))


def say_cannot_use(action_id: str) -> None:
    """A key for an action whose entry is greyed out (a bot is running, no game is chosen...)."""
    speech.speak(_("{action} can't be used now.", action=shortcuts.label(shortcuts.BY_ID[action_id])))


def install_accelerators(frame: Any) -> None:
    """The window's accelerators for the actions whose keys work in Uncle Farmer only. A key that
    works from anywhere is a hotkey instead, which reaches this window too - unless another program
    holds it (hotkeys_refused): then it works at least here."""
    table: shortcuts.Table = frame.shortcut_table
    refused: set[str] = getattr(frame, "hotkeys_refused", set())
    entries: list[wx.AcceleratorEntry] = []
    for a in shortcuts.ACTIONS:
        s = table[a.id]
        here = s.where in (shortcuts.IN_APP, shortcuts.IN_GAMES) or a.id in refused
        if not s.keys or not here or a.id not in frame.action_handlers:
            continue
        entry = wx.AcceleratorEntry()
        if entry.FromString(s.keys):
            entry.Set(entry.GetFlags(), entry.GetKeyCode(), frame.action_ids[a.id])
            entries.append(entry)
    frame.SetAcceleratorTable(wx.AcceleratorTable(entries))


def menu_label(frame: Any, action_id: str, base: str) -> str:
    """A menu entry's label with its keys after a tab, as Windows shows them."""
    table: shortcuts.Table = frame.shortcut_table
    return shortcut_label(base, table[action_id].keys)


def window_of(pid: int) -> int | None:
    """The game's main window: its first visible top-level window with a title."""
    if sys.platform != "win32":
        return None
    user32 = ctypes.windll.user32
    found: list[int] = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def each(hwnd: int | None, _param: int | None) -> bool:
        if not hwnd or not user32.IsWindowVisible(hwnd) or not user32.GetWindowTextLengthW(hwnd):
            return True
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            found.append(hwnd)
            return False
        return True
    user32.EnumWindows.argtypes = (proc, ctypes.c_void_p)
    user32.EnumWindows(proc(each), None)
    return found[0] if found else None


def bring_forward(hwnd: int) -> bool:
    user32 = ctypes.windll.user32
    user32.ShowWindow.argtypes = (ctypes.c_void_p, ctypes.c_int)
    user32.SetForegroundWindow.argtypes = (ctypes.c_void_p,)
    user32.IsIconic.argtypes = (ctypes.c_void_p,)
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    return bool(user32.SetForegroundWindow(hwnd))


def _hotkey_callback(
    frame: Any,
    action_id: str,
    rev: int,
    keys_str: str,
    where: str,
) -> Callable[[object], None]:
    def on_event(_e: object) -> None:
        on_hotkey = getattr(frame, "on_hotkey", None)
        if callable(on_hotkey):
            on_hotkey(action_id, expected_revision=rev, expected_keys=keys_str, expected_where=where)
        else:
            KeysMixin.on_hotkey(
                frame, action_id, expected_revision=rev, expected_keys=keys_str, expected_where=where,
            )

    return on_event


def _register_and_bind(
    frame: Any,
    hid: int,
    action_id: str,
    shortcut: shortcuts.Shortcut,
    rev: int,
    mods: int,
    vk: int,
) -> bool:
    if not frame.RegisterHotKey(hid, mods | MOD_NOREPEAT, vk):
        return False
    frame.hotkeys.append(hid)
    frame.Bind(wx.EVT_HOTKEY, _hotkey_callback(frame, action_id, rev, shortcut.keys, shortcut.where), id=hid)
    return True


def _bind_hotkey(frame: Any, hid: int, action_id: str, shortcut: shortcuts.Shortcut, rev: int) -> bool | None:
    """Register one hotkey unless its trigger key is already physically held; returns None if held."""
    mods, vk = shortcuts.hotkey(shortcut.keys)
    blocked: dict[int, tuple[int, str, shortcuts.Shortcut, int, int]] = getattr(frame, "held_blocked_hotkeys", None) or {}
    frame.held_blocked_hotkeys = blocked
    suppressed: dict[str, int] = getattr(frame, "suppressed_held_actions", None) or {}
    frame.suppressed_held_actions = suppressed
    if key_held(vk):
        blocked[hid] = (rev, action_id, shortcut, mods, vk)
        suppressed[action_id] = vk
        return None
    return _register_and_bind(frame, hid, action_id, shortcut, rev, mods, vk)


def _flush_released_hotkeys(frame: Any) -> None:
    """Register deferred hotkeys and clear suppression once physically held keys are released."""
    rev: int = getattr(frame, "shortcut_revision", 0)
    blocked: dict[int, tuple[int, str, shortcuts.Shortcut, int, int]] = getattr(frame, "held_blocked_hotkeys", None) or {}
    suppressed: dict[str, int] = getattr(frame, "suppressed_held_actions", None) or {}
    for hid in list(blocked):
        entry_rev, action_id, shortcut, mods, vk = blocked[hid]
        if entry_rev != rev:
            blocked.pop(hid, None)
            continue
        if key_held(vk):
            continue
        blocked.pop(hid, None)
        suppressed.pop(action_id, None)
        in_games = shortcut.where == shortcuts.IN_GAMES and getattr(frame, "game_keys_on", False)
        if shortcut.where != shortcuts.EVERYWHERE and not in_games:
            continue
        if _register_and_bind(frame, hid, action_id, shortcut, rev, mods, vk) and in_games:
            held: list[int] = getattr(frame, "game_hotkeys", None) or []
            held.append(hid)
            frame.game_hotkeys = held
    for act in [k for k, vk in suppressed.items() if not key_held(vk)]:
        suppressed.pop(act, None)


def _instance_matches(frame: Any, pid: int, live_instance: int | None) -> bool:
    """Whether live_instance still matches the managed game instance recorded for pid."""
    instances: dict[int, int | None] | None = getattr(frame, "game_instances", None)
    if instances is None:
        instances = {}
        frame.game_instances = instances
    if pid not in instances:
        instances[pid] = live_instance
        return True
    expected = instances[pid]
    return expected is None or live_instance == expected


def _drop_game_keys(frame: Any) -> None:
    held: list[int] = getattr(frame, "game_hotkeys", None) or []
    blocked: dict[int, tuple[int, str, shortcuts.Shortcut, int, int]] = getattr(frame, "held_blocked_hotkeys", None) or {}
    for hid in [k for k, v in blocked.items() if v[2].where == shortcuts.IN_GAMES]:
        blocked.pop(hid, None)
    for hotkey in held:
        frame.UnregisterHotKey(hotkey)
        frame.Unbind(wx.EVT_HOTKEY, id=hotkey)
        if hotkey in frame.hotkeys:
            frame.hotkeys.remove(hotkey)
    frame.game_hotkeys = []


def _eligible_games_focus(
    frame: Any,
    focus: ForegroundFocus | None,
    *,
    modal: bool,
    expected_focus: ForegroundFocus | None = None,
) -> bool:
    """Whether focus still targets an allowed window and live process instance for IN_GAMES."""
    if focus is None:
        return False
    if expected_focus is not None:
        if focus.pid != expected_focus.pid:
            return False
        if expected_focus.hwnd is not None and focus.hwnd != expected_focus.hwnd:
            return False
        if expected_focus.instance is not None and focus.instance != expected_focus.instance:
            return False
    if focus.pid == os.getpid():
        return not modal
    if getattr(frame, "game_keys_on", None) is False:
        return False
    if not any(g[0] == focus.pid for g in frame.games):
        return False
    return _instance_matches(frame, focus.pid, focus.instance)


def _binding_ready(
    frame: Any,
    action_id: str,
    *,
    expected_revision: int | None,
    expected_keys: str | None,
    expected_where: str | None,
) -> tuple[shortcuts.Action, shortcuts.Shortcut] | None:
    action = shortcuts.BY_ID.get(action_id)
    if action is None:
        return None
    if expected_revision is not None and expected_revision != getattr(frame, "shortcut_revision", 0):
        return None
    table: shortcuts.Table = getattr(frame, "shortcut_table", shortcuts.defaults())
    current = table.get(action_id)
    if current is None:
        return None
    if expected_keys is not None and (not current.keys or current.keys != expected_keys):
        return None
    if expected_where is not None and current.where != expected_where:
        return None
    suppressed: dict[str, int] = getattr(frame, "suppressed_held_actions", None) or {}
    if action_id in suppressed and key_held(suppressed[action_id]):
        return None
    return action, current


class KeysMixin(FrameParts):
    shortcut_table: shortcuts.Table
    action_handlers: dict[str, Handler]      # action id -> what it does (the menus' own handlers)
    action_ids: dict[str, int]               # action id -> its command id (a menu item's, or its own)
    menu_bases: dict[str, tuple[wx.MenuItem, str]]   # action id -> its menu item and label without keys
    action_copies: dict[str, list[tuple[wx.MenuItem, str]]]   # action id -> its entries in other menus, likewise
    hotkeys_refused: set[str]                # actions whose everywhere keys another program holds
    game_hotkeys: list[int]                  # the hotkeys held while a game is in front (IN_GAMES)
    game_keys_on: bool
    game_keys_refused: set[tuple[str, str]]  # (action, keys) another program held: said once
    shortcut_revision: int
    held_blocked_hotkeys: dict[int, tuple[int, str, shortcuts.Shortcut, int, int]]
    suppressed_held_actions: dict[str, int]
    game_front_focus: ForegroundFocus | None

    def load_shortcuts(self) -> None:
        """The player's shortcuts. What their file holds that can't be used goes into the log, said
        once; without a file, one is written with every default, for the player to find and edit."""
        table, problems = shortcuts.load()
        self.shortcut_table = table
        for line in problems:
            self._append(line, False)
        if problems:
            self.say(_("Some keyboard shortcuts couldn't be used: see the Log tab, or File, Keyboard shortcuts."))
        if not os.path.exists(shortcuts.file_path()):
            try:
                shortcuts.save(table)
            except OSError:
                pass                      # the defaults work all the same

    def register_hotkeys(self) -> None:
        """Hold a Windows hotkey for each action whose keys work from anywhere (again after a change:
        the old ones are let go first). A key another program holds is said in the log."""
        from ... import applog
        for hotkey in self.hotkeys:
            self.UnregisterHotKey(hotkey)
            self.Unbind(wx.EVT_HOTKEY, id=hotkey)
        self.hotkeys = []
        rev: int = getattr(self, "shortcut_revision", 0) + 1
        self.shortcut_revision = rev
        self.game_hotkeys, self.game_keys_on = [], False    # held again at the next look at the front
        self.held_blocked_hotkeys = {}
        self.suppressed_held_actions = {}
        self.game_front_focus = None
        before: set[str] = getattr(self, "hotkeys_refused", set())
        self.hotkeys_refused = set()
        wanted = 0
        for i, a in enumerate(shortcuts.ACTIONS):
            s = self.shortcut_table[a.id]
            if not s.keys or s.where != shortcuts.EVERYWHERE:
                continue
            wanted += 1
            hid = HOTKEY_BASE + i
            bound = _bind_hotkey(self, hid, a.id, s, rev)
            if bound is False:
                applog.bootup.problem("%s is taken by another program: %s works only in the bot" % (s.keys, a.id))
                self.hotkeys_refused.add(a.id)
                self._append(_("Another program is using {keys}, so {action} works only in Uncle Farmer.",
                               keys=s.keys, action=shortcuts.label(a)), False)
        applog.bootup.note("hotkeys held: %d of %d" % (len(self.hotkeys), wanted))
        if self.hotkeys_refused != before:
            install_accelerators(self)          # a refused key works in the bot at least

    def follow_front_keys(self, front: int | None) -> None:
        """The keys that work in the games only: held as hotkeys while one of our games is in front,
        let go otherwise (in the bot's own window they are its accelerators). Called with the window
        in front four times a second; only a change is acted on."""
        if self.destroyed:
            return
        _flush_released_hotkeys(self)
        want = front is not None and any(g[0] == front for g in self.games)
        if want and front is not None:
            want = _instance_matches(self, front, process_instance(front))
        if want != getattr(self, "game_keys_on", False):
            self.game_keys_on = want
            if want:
                self.hold_game_keys()
            else:
                self.drop_game_keys()
        if want and front is not None:
            focus = foreground_focus()
            self.game_front_focus = (
                focus if focus is not None and focus.pid == front
                else ForegroundFocus(pid=front, instance=process_instance(front))
            )
        else:
            self.game_front_focus = None

    def hold_game_keys(self) -> None:
        """A hotkey for each action that works in the games only. A key another program holds is said
        once in the log (it still works in the bot's window)."""
        from ... import applog
        held: list[int] = getattr(self, "game_hotkeys", None) or []
        refused: set[tuple[str, str]] = getattr(self, "game_keys_refused", None) or set()
        self.game_keys_refused = refused
        rev: int = getattr(self, "shortcut_revision", 0)
        for i, a in enumerate(shortcuts.ACTIONS):
            s = self.shortcut_table[a.id]
            if not s.keys or s.where != shortcuts.IN_GAMES:
                continue
            hid = HOTKEY_BASE + i
            bound = _bind_hotkey(self, hid, a.id, s, rev)
            if bound is True:
                held.append(hid)
            elif bound is False and (a.id, s.keys) not in refused:
                refused.add((a.id, s.keys))
                applog.bootup.problem("%s is taken by another program: %s works only in the bot" % (s.keys, a.id))
                self._append(_("Another program is using {keys}, so {action} works only in Uncle Farmer.",
                               keys=s.keys, action=shortcuts.label(a)), False)
        self.game_hotkeys = held

    def drop_game_keys(self) -> None:
        _drop_game_keys(self)

    def apply_shortcuts(self, table: shortcuts.Table) -> None:
        """New shortcuts, at once: the menus' labels, the accelerators and the hotkeys."""
        self.shortcut_table = table
        for action_id, (item, base) in self.menu_bases.items():
            item.SetItemLabel(menu_label(self, action_id, base))
        for action_id, copies in getattr(self, "action_copies", {}).items():
            for entry, base in copies:
                entry.SetItemLabel(menu_label(self, action_id, base))
        install_accelerators(self)
        for window in getattr(self, "chat_windows", {}).values():
            window.set_reply_key()
        self.register_hotkeys()

    def open_shortcuts(self) -> None:
        from ..shortcutkeys import ShortcutsDialog
        _drop_game_keys(self)
        self.game_keys_on = False
        self.game_front_focus = None
        with ShortcutsDialog(self, self.shortcut_table) as d:
            if d.ShowModal() == wx.ID_OK:
                self.apply_shortcuts(d.table)

    # ---------------------------------------------------------------- a key pressed
    def on_hotkey(
        self,
        action_id: str,
        *,
        expected_revision: int | None = None,
        expected_keys: str | None = None,
        expected_where: str | None = None,
        expected_focus: ForegroundFocus | None = None,
    ) -> None:
        """A key from anywhere: recheck configuration, foreground window and process instance right
        before dispatch; for the game in front (when eligible), make it the selected one first."""
        if self.destroyed:
            return
        ready = _binding_ready(
            self, action_id, expected_revision=expected_revision, expected_keys=expected_keys, expected_where=expected_where,
        )
        if ready is None:
            return
        action, current = ready
        focus = foreground_focus()
        modal = not self.IsEnabled()            # a window of ours is open over this one
        if current.where == shortcuts.IN_GAMES and not _eligible_games_focus(
            self, focus, modal=modal, expected_focus=expected_focus,
        ):
            return
        if modal and not action.quiet:
            speech.speak(_("Close the open Uncle Farmer window first."))
            return
        front = focus.pid if focus is not None else None
        # not while a window of ours is open: it may be about the selected game (Keyboard Manager); not
        # for the commands about the selected game, so that the next game, then the next, goes round
        if (not modal and action_id not in SELECTED_GAME and front is not None and front != self.selected_pid()
                and any(g[0] == front for g in self.games)
                and _instance_matches(self, front, focus.instance if focus is not None else None)):
            self.select_game(front)
        if self.destroyed or _binding_ready(
            self, action_id, expected_revision=expected_revision, expected_keys=expected_keys, expected_where=expected_where,
        ) is None:
            return
        if current.where == shortcuts.IN_GAMES and not _eligible_games_focus(
            self, foreground_focus(), modal=not self.IsEnabled(), expected_focus=expected_focus,
        ):
            return
        if not action.quiet:
            if self.IsIconized():
                self.Iconize(False)
            self.Raise()
            self.SetFocus()
        if not self.destroyed:
            self.do_action(action_id)

    def do_action(self, action_id: str) -> None:
        """Run an action as its menu entry does: not while its entry is greyed out."""
        if self.destroyed:
            return
        handler = self.action_handlers.get(action_id)
        if handler is None:
            return
        self.sync_action_menus()
        item = self.action_items.get(action_id)
        if item is not None and not item.IsEnabled():
            say_cannot_use(action_id)
            return
        handler(None)

    # ---------------------------------------------------------------- the commands made for keys
    def select_game(self, pid: int) -> None:
        index = next((i for i, g in enumerate(self.games) if g[0] == pid), None)
        if index is not None:
            select_row(self.game_list, index)

    def next_game(self, step: int = 1) -> None:
        """Select the next (or, step -1, the previous) game in the list, round the end, and say it."""
        if not self.games:
            speech.speak(_("No game with the agent is running."))
            return
        i = self.selected_index()
        index = 0 if i is None else (i + step) % len(self.games)
        if index != i:
            select_row(self.game_list, index)
        speech.speak(self.game_said(index), interrupt=True)

    def game_said(self, index: int) -> str:
        """The game as the list shows it: character, map, what its bot does."""
        return ", ".join(t for t in self.game_row(self.games[index]) if t)

    def speak_status(self) -> None:
        """The selected game: the list's row, then what its bot is doing and the HP, when read."""
        i = self.selected_index()
        if i is None:
            speech.speak(_("No game with the agent is running.") if not self.games else _("Select a game first."))
            return
        pid = self.games[i][0]
        parts = [self.game_said(i)]
        if pid in self.runs and self.last_line.get(pid):
            parts.append(self.last_line[pid])
        if self.snap and self.snap[0] == pid:
            hp = self.fields["hp"].GetValue()
            if hp:
                parts.append(_("HP {hp}", hp=hp))
        speech.speak(". ".join(parts), interrupt=True)

    def show_game(self) -> None:
        """Bring the selected game's window to the front (and out of the taskbar)."""
        i = self.selected_index()
        if i is None:
            speech.speak(_("No game with the agent is running.") if not self.games else _("Select a game first."))
            return
        pid = self.games[i][0]
        hwnd = window_of(pid)
        if hwnd is None or not bring_forward(hwnd):
            speech.speak(_("Couldn't bring {name} to the front.", name=self.game_said(i)))
