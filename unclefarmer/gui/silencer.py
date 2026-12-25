"""Edit a sound-silencer draft; only Save changes the game or saved file."""
from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import wx

from .. import numerals, silencer, speech
from ..i18n import _, label_name
from ..link import AgentLink
from .common import CONTROL_GAP, Dialog, MARGIN, SECTION_GAP, labeled, modal
from .listgestures import Act, ListGestures


class SilencerDialog(Dialog):
    def __init__(self, parent: wx.Window, pid: int, character: str | None,
                 on_closed: Callable[[], None], *, start_discovery: bool = True) -> None:
        super().__init__(parent, title=_("Sound Silencer - {name}", name=character or _("game")), size=wx.Size(680, 530))
        self.pid = pid
        self.host = parent
        self.on_closed = on_closed
        self.closed = False
        self.saving = False
        self.deferred = False      # saved, but a script holds the game's mute list: the rules go in when it ends
        self.known: set[int] = set()
        self.read = False          # the available sound IDs have been read (found or not)
        self.rows: list[dict[str, Any]] = []
        self.ids: dict[bool, list[int]] = {False: [], True: []}
        load_error = ""
        try:
            self.rows = [dict(row) for row in silencer.load(strict=True)]
        except OSError as e:
            load_error = _("The saved sound list could not be read, so it is left as it is: {error}", error=e)
        except (ValueError, RuntimeError) as e:
            load_error = _("The saved sound list is not valid, so it is left as it is. Correct or remove "
                           "sound_silencer in settings.json: {error}", error=e)
        panel = wx.Panel(self)
        box = wx.BoxSizer(wx.VERTICAL)
        self.entry = labeled(panel, box, _("Sound &ID:"), lambda w: wx.TextCtrl(w, style=wx.TE_PROCESS_ENTER))
        self.add_button = wx.Button(panel, label=_("&Add"))
        box.Add(self.add_button, 0, wx.TOP | wx.BOTTOM, 8)
        self.lists: dict[bool, wx.ListBox] = {}
        for muted, label in ((False, _("S&ounds:")), (True, _("&Muted Sounds:"))):
            control = labeled(panel, box, label, lambda w: wx.ListBox(w, style=wx.LB_SINGLE), 1)
            self.lists[muted] = control
        self.status = labeled(panel, box, _("Status:"), lambda w: wx.TextCtrl(
            w, value=load_error or _("Reading available sound IDs..."), style=wx.TE_READONLY | wx.TE_MULTILINE))
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.save_button = wx.Button(panel, label=_("&Save"))
        self.close_button = wx.Button(panel, wx.ID_CLOSE, _("Close without saving"))
        row.Add(self.save_button, 0, wx.RIGHT, CONTROL_GAP)
        row.Add(self.close_button)
        box.Add(row, 0, wx.TOP, SECTION_GAP)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(box, 1, wx.EXPAND | wx.ALL, MARGIN)
        panel.SetSizer(outer)
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(panel, 1, wx.EXPAND)
        self.SetSizer(layout)
        self.add_button.Bind(wx.EVT_BUTTON, lambda e: self.add())
        self.entry.Bind(wx.EVT_TEXT_ENTER, lambda e: self.add())
        self.save_button.Bind(wx.EVT_BUTTON, lambda e: self.save())
        self.close_button.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        # the keys and the menu every list has; Enter, Delete and F2 with Ctrl, Alt or Shift held are left to the
        # list here (they always were)
        self.gestures = {muted: ListGestures(control, self.actions(muted), size=lambda muted=muted: len(self.ids[muted]),
                                             strict=True)
                         for muted, control in self.lists.items()}
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.Bind(wx.EVT_WINDOW_DESTROY, self.on_destroy)
        self.SetAcceleratorTable(wx.AcceleratorTable([(wx.ACCEL_NORMAL, wx.WXK_ESCAPE, wx.ID_CLOSE)]))
        self.Bind(wx.EVT_MENU, lambda e: self.Close(), id=wx.ID_CLOSE)
        self.add_button.Disable()
        self.load_failed = bool(load_error)
        self.save_button.Enable(not self.load_failed)
        self.refresh_lists()
        self.entry.SetFocus()
        if load_error:
            speech.speak(load_error)     # the status field has no focus: the screen reader wouldn't say it
        if start_discovery:
            threading.Thread(target=self.discover, name="sound-ids", daemon=True).start()

    def discover(self) -> None:
        known: set[int]
        try:
            known, error = silencer.known_ids(self.pid), ""
        except (OSError, ValueError, RuntimeError) as e:
            known = set[int]()
            error = str(e)
        if not self.closed:
            wx.CallAfter(self.discovered, known, error)

    def discovered(self, known: set[int], error: str = "") -> None:
        if self.closed:
            return
        self.known = known
        self.read = True
        self.add_button.Enable(bool(known) and not self.saving and not self.load_failed)
        if not self.load_failed:
            self.status.SetValue(error or (_("Changes are a draft until Save.") if known else
                                          _("Available sound IDs could not be read. Adding sounds is unavailable.")))

    def refresh_lists(self, select: int | None = None) -> None:
        for muted, control in self.lists.items():
            rows = [row for row in self.rows if row["muted"] == muted]
            self.ids[muted] = [row["id"] for row in rows]
            control.Set([row_label(row) for row in rows])
            if select in self.ids[muted]:
                control.SetSelection(self.ids[muted].index(select))

    def add(self) -> None:
        if self.saving or self.load_failed:
            return
        text = self.entry.GetValue().strip()
        number = numerals.to_int(text) if len(text) <= 5 else None
        if number is None or not 1 <= number <= 99999:
            self.status.SetValue(_("Enter a sound ID between 1 and 99999."))
            return
        sound_id = number
        if not self.read:        # Enter before the sounds are listed: none can be called unavailable yet
            self.status.SetValue(_("Still reading the available sound IDs. Try again in a moment."))
            return
        if sound_id not in self.known:
            self.status.SetValue(_("That sound ID is not in this game's available sound files."))
            return
        if any(row["id"] == sound_id for row in self.rows):
            self.status.SetValue(_("That sound ID is already in the lists."))
            return
        self.rows.append({"id": sound_id, "name": "", "muted": False})
        self.entry.Clear()
        self.refresh_lists(sound_id)
        self.status.SetValue(_("Added to the draft. Choose Save to apply."))

    def move(self, sound_id: int) -> None:
        if self.saving:
            return
        for row in self.rows:
            if row["id"] == sound_id:
                row["muted"] = not row["muted"]
                self.refresh_lists(sound_id)
                return

    def remove(self, sound_id: int) -> None:
        if not self.saving:
            self.rows = [row for row in self.rows if row["id"] != sound_id]
            self.refresh_lists()

    def rename(self, sound_id: int, name: str) -> bool:
        if self.saving:
            return False
        proposed = [dict(row, name=name) if row["id"] == sound_id else dict(row) for row in self.rows]
        try:
            checked = silencer.validate(proposed)
        except ValueError as e:
            self.status.SetValue(str(e))
            return False
        self.rows = [dict(row) for row in checked]
        self.refresh_lists(sound_id)
        return True

    def ask_rename(self, sound_id: int) -> None:
        row = next((row for row in self.rows if row["id"] == sound_id), None)
        if row is None:
            return
        with modal(wx.TextEntryDialog(self, _("Sound name:"), _("Rename sound"), value=row["name"])) as dialog:
            if dialog.ShowModal() == wx.ID_OK:
                self.rename(sound_id, dialog.GetValue())

    def actions(self, muted: bool) -> list[Act]:
        """What a list can do with its selected sound: Enter (and Alt+Right from Sounds, Alt+Left from Muted
        Sounds) moves it to the other list, F2 renames it, Delete removes it, Ctrl+N goes to the Sound ID box (so
        does the menu's Add: it takes the focus there, the menu doesn't give it back to the list)."""
        def sound() -> int:
            return self.ids[muted][self.lists[muted].GetSelection()]

        def idle() -> bool:
            return not self.saving
        return [
            Act("add", _("&Add"), lambda: self.entry.SetFocus(), can=lambda: self.add_button.IsEnabled(), moves_focus=True),
            Act("rename", _("Re&name"), lambda: self.ask_rename(sound()), can=idle),
            Act("", _("Move to &Sounds List") if muted else _("Move to &Mute List"), lambda: self.move_from(muted),
                can=idle, enter=True, also=("left",) if muted else ("right",)),
            Act("remove", _("&Remove"), lambda: self.remove(sound()), can=idle),
        ]

    def move_from(self, muted: bool) -> None:
        """Move the selected sound to the other list; the next sound is the selected one of the list it left."""
        control = self.lists[muted]
        index = control.GetSelection()
        sound_id = self.ids[muted][index]
        row = next((r for r in self.rows if r["id"] == sound_id), None)
        self.move(sound_id)
        left = len(self.ids[muted])
        if left:
            control.SetSelection(min(index, left - 1))
        if row is not None and row["muted"] != muted:         # it moved: say where it went
            target = _("&Muted Sounds:") if row["muted"] else _("S&ounds:")
            speech.answer(_("{name} moved to {list}", name=row_label(row), list=label_name(target)))

    def save(self) -> None:
        if self.saving or self.load_failed:
            return
        try:
            rows = silencer.validate(self.rows)
        except ValueError as e:
            self.status.SetValue(str(e))
            return
        if rows and not self.read:       # the sounds are still being listed: none can be called unavailable yet
            self.status.SetValue(_("Still reading the available sound IDs. Choose Save again in a moment."))
            return
        # with no list of the game's sounds at all (its folder or index unreadable) nothing can be called
        # unavailable: the sounds already in the lists may still be moved, renamed, removed and saved
        unknown = [row["id"] for row in rows if row["id"] not in self.known] if self.known else []
        if unknown:
            self.status.SetValue(_("These sound IDs are not available in this game: {ids}", ids=", ".join(map(str, unknown))))
            return
        self.saving = True
        for control in (self.entry, self.add_button, self.save_button, self.close_button, *self.lists.values()):
            control.Disable()
        self.status.SetValue(_("Saving and applying sound settings..."))
        threading.Thread(target=self.save_worker, args=(rows,), name="sound-silencer-save", daemon=True).start()

    def save_worker(self, rows: list[dict[str, Any]]) -> None:
        error = ""
        pid = self.pid
        class DeferredLink:
            def json(self, line: str) -> Any:
                with AgentLink(pid=pid, timeout=3) as link:
                    return link.json(line)
        deferred = False
        try:
            deferred = silencer.save(rows, DeferredLink(), pid=pid) is False
        except (OSError, ValueError, RuntimeError) as e:
            error = str(e)
        persisted: list[dict[str, Any]] | None = None
        try:
            persisted = [dict(row) for row in silencer.load(strict=True)]
        except (OSError, ValueError, RuntimeError):
            pass
        if not self.closed:
            wx.CallAfter(self.saved, error, persisted, deferred)

    def saved(self, error: str, persisted: list[dict[str, Any]] | None = None, deferred: bool = False) -> None:
        if self.closed:
            return
        self.saving = False
        self.deferred = deferred and not error
        app_settings = getattr(self.host, "s", None)
        if isinstance(app_settings, dict) and persisted is not None:
            app_settings["sound_silencer"] = [dict(row) for row in persisted]
        if not error:
            self.finish()
            if self.IsModal():
                self.EndModal(wx.ID_OK)
            else:
                self.Destroy()
            return
        for control in (self.entry, self.save_button, self.close_button, *self.lists.values()):
            control.Enable()
        self.add_button.Enable(bool(self.known))
        self.status.SetValue(error)             # (success closed the dialog above: the main window says so)

    def finish(self) -> None:
        if not self.closed:
            self.closed = True
            self.on_closed()

    def on_close(self, event: wx.CloseEvent) -> None:
        if self.saving and event.CanVeto():
            event.Veto()
            return
        self.finish()
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)
        else:
            self.Destroy()

    def on_destroy(self, event: wx.WindowDestroyEvent) -> None:
        if event.GetEventObject() is self:
            self.finish()
        event.Skip()


def row_label(row: dict[str, Any]) -> str:
    return _("{name} ({id})", name=row["name"], id=row["id"]) if row["name"] else str(row["id"])
