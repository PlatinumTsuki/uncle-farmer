"""Help, Prepare a report: which days, where to save, then the zip (report.py) built off the
window's thread, and a message that says where it went or why it couldn't. One report at a time:
"Preparing the report" is spoken as it starts (a week of logs takes some seconds), and a second
ask while it runs is told so instead of writing the same file twice."""

from __future__ import annotations

import os
import threading

import wx

from .. import report, speech, updater
from ..i18n import _
from .common import ask, error, info

_busy = threading.Event()               # a report is being built


def day_choices() -> list[str]:
    return [_("Today"), _("The last 3 days"), _("The last 7 days")]


def prepare_report(parent: wx.Window) -> None:
    if _busy.is_set():
        info(parent, _("A report is already being prepared. Its message comes when it is saved."))
        return
    d = wx.SingleChoiceDialog(
        parent, _("Which days should the report hold?") + "\n" + _(
            "It also holds your character profiles, plans, scripts and settings (character names, trusted "
            "players and your saved replies among them). E-mail addresses and the Windows user name are hidden."),
        _("Prepare a report"), day_choices())
    try:
        if d.ShowModal() != wx.ID_OK:
            return
        days = report.DAYS[max(0, d.GetSelection())]
    finally:
        d.Destroy()
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    f = wx.FileDialog(parent, _("Save the report"), defaultDir=desktop if os.path.isdir(desktop) else "",
                      defaultFile=report.default_name(), wildcard=_("Zip files") + " (*.zip)|*.zip",
                      style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT)
    try:
        if f.ShowModal() != wx.ID_OK:
            return
        target: str = f.GetPath()
    finally:
        f.Destroy()
    if not target.lower().endswith(".zip"):
        target += ".zip"
        # the dialog asked about the name as typed, not this one
        if os.path.exists(target) and not ask(parent, _("{path} already exists. Replace it?", path=target)):
            return
    start(parent, target, days)


def start(parent: wx.Window, target: str, days: int) -> None:
    """Build the report off the window's thread; the message comes back on it."""
    version = updater.installed_version()
    _busy.set()
    speech.speak(_("Preparing the report..."))

    def work() -> None:
        try:
            count, skipped = report.build(target, days, version=version)
        except Exception as e:             # no room, no right to write there, anything else
            wx.CallAfter(_failed, parent, target, e)
            return
        finally:
            _busy.clear()
        wx.CallAfter(_done, parent, target, count, skipped)

    threading.Thread(target=work, name="report", daemon=True).start()


def _failed(parent: wx.Window, target: str, e: Exception) -> None:
    if not parent:              # the window closed meanwhile
        return
    error(parent, _("The report couldn't be saved to {path}: {error}", path=target, error=e))


def _done(parent: wx.Window, target: str, count: int, skipped: list[str]) -> None:
    if not parent:
        return
    text = _("Report saved: {path}\n{count} files. E-mail addresses in it are hidden. Send this one file to the "
             "developers.", path=target, count=count)
    if skipped:
        text += "\n" + _("Couldn't be read: {names}", names=", ".join(skipped))
    info(parent, text)
