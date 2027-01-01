"""Start Uncle Farmer.

    python -m unclefarmer            the app
    python -m unclefarmer --strings  refresh lang/unclefarmer.pot, merge the .po files, compile them
    python -m unclefarmer --merge-ids <files>
                                     fold players' profiles/_learned_ids.json into data/ids.json
    UncleFarmer.exe --apply-update <app folder> <pid> <version> [<token>] [--bootstrap]
                                     (the updater's own step, run by bootstrap.exe: see updater.py)
    UncleFarmer.exe --self-test <report.json>
                                     check the copy without a window (selftest.py; CI runs it)
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import wx

    from .applog import Lifecycle


def _merge_ids(files: list[str]) -> None:
    """Players' profiles/_learned_ids.json folded into data/ids.json (see idsmerge)."""
    from . import idsmerge, settings
    if not files:
        print("usage: python -m unclefarmer --merge-ids <_learned_ids.json> [...]")
        return
    for line in idsmerge.merge(files, settings.load_app().get("game_folder", "")):
        print(line)


def main() -> None:
    if "--recover-update" in sys.argv:
        # The native bootstrap invokes this only in the immutable rescue runtime.
        # Do not import updater, wx, settings or normal application modules here.
        import os
        from . import update_recovery as recovery
        recovery_app: str | None = None
        trusted_recovery = False
        try:
            index = sys.argv.index("--recover-update")
            if len(sys.argv) != index + 2:
                raise recovery.RecoveryError("expected one recovery application directory")
            recovery_app = os.path.abspath(sys.argv[index + 1])
            expected = os.path.join(recovery_app, recovery.HERE, "runtime")
            packaged = "__compiled__" in globals() or bool(getattr(sys, "frozen", False))
            # The folder, not the file: Nuitka's sys.executable is a python.exe beside UncleFarmer.exe
            # (comparing the exe name refused every real rescue). same_path: it may also be the 8.3
            # short name of the folder bootstrap.exe passed ("UNCLEF~1" for "Uncle Farmer").
            if not packaged or not recovery.same_path(os.path.dirname(os.path.abspath(sys.executable)), expected):
                raise recovery.RecoveryError("recovery must run in the independent rescue runtime")
            trusted_recovery = True
            recovery.recover(recovery_app)
        except Exception as error:
            import traceback
            if trusted_recovery and recovery_app is not None:
                try:
                    recovery.log_error(recovery_app, traceback.format_exc())
                except Exception:
                    pass  # stderr still reports failure if the recovery log is unwritable.
            print("Update recovery stopped; files and backups preserved: %s" % error, file=sys.stderr)
            sys.exit(1)
        return
    if "--apply-update" in sys.argv:
        from . import updater
        sys.exit(updater.run_apply(sys.argv[sys.argv.index("--apply-update") + 1:]))
    if "--self-test" not in sys.argv:      # CI's check of a built copy runs where it likes, and shows no box
        _check_folder()
    from . import paths
    recovered = "--recovered" in sys.argv       # bootstrap.exe has just run the recovery
    if recovered:
        sys.argv.remove("--recovered")
    if paths.frozen():
        _check_updates_state(recovered, "--self-test" in sys.argv)
    if "--self-test" in sys.argv:
        from . import selftest
        i = sys.argv.index("--self-test")
        sys.exit(selftest.run(sys.argv[i + 1] if i + 1 < len(sys.argv) else "self-test.json"))
    from . import i18n
    if "--strings" in sys.argv:
        path, n = i18n.write_template()
        print("%d strings written to %s" % (n, path))
        return
    if "--merge-ids" in sys.argv:
        _merge_ids(sys.argv[sys.argv.index("--merge-ids") + 1:])
        return
    from . import applog
    boot = applog.bootup
    boot.begin(_about())
    app = _start_logged(boot)
    if app is None:
        return
    # wx.App.MainLoop is wxPython's own Python wrapper (it restores stdio after the loop) and its stub
    # leaves it unannotated; nothing here reads what it returns
    app.MainLoop()  # pyright: ignore[reportUnknownMemberType]
    _finish(applog.teardown)


def _check_folder() -> None:
    """Said before anything is written: started from inside a zip (a temporary folder) or from a folder
    nothing can be written in (startcheck). Once the box is closed, this copy ends when it is in a
    temporary folder; else the start goes on."""
    try:
        from . import startcheck
        found = startcheck.warning()
        if found is None:
            return
        text, close = found
        _message_box(text, 0x30 | 0x10000)      # MB_ICONWARNING | MB_SETFOREGROUND
        if close:
            sys.exit(0)
    except Exception as e:      # a look that fails must not stop the start
        from .errors import carry_on
        carry_on(e, "looking at the app's folder")


def _unfinished_update(app: str) -> bool:
    """An interrupted update (or a journal nobody can read) that bootstrap.exe has to recover first."""
    from . import update_recovery as recovery
    try:
        transaction = recovery.load(app)
    except recovery.RecoveryError:
        return True
    return transaction is not None and transaction["state"] not in recovery.TERMINAL


def _check_updates_state(recovered: bool, self_test: bool = False) -> None:
    """Before anything else starts: never beside another process's update, and an interrupted one goes
    to bootstrap.exe first. A second start during the open app's own download first brings that
    window forward, and only then says what is going on. A self-test reads the copy and writes
    nothing: only the copier replacing files stops it, not a download or an unpacking."""
    from . import instance, paths, updater
    holder = updater.update_holder()
    if holder is not None and not (self_test and holder["what"] in updater.PREPARING):
        if not self_test:
            instance.focus_existing()       # no window (the copier closed the app): nothing happens
        _say_and_exit("An update of Uncle Farmer is being downloaded or installed right now. Wait until it has "
                      "finished, then start Uncle Farmer again.")
    if _unfinished_update(paths.APP):
        _hand_to_bootstrap(paths.APP, recovered)


def _hand_to_bootstrap(app: str, recovered: bool) -> None:
    """Let bootstrap.exe recover the update and start this app again; this copy ends. Never twice
    in a row: when bootstrap.exe has just started this app (--recovered: after a recovery, or when it
    could not start its rescue copy) and the update is still unfinished, settle it here or say so."""
    import os
    import subprocess
    from . import update_recovery as recovery, updater
    bootstrap = os.path.join(app, recovery.BOOTSTRAP)
    # Only a current bootstrap (its protocol marker) speaks --relaunch: an older one would take it
    # for an app argument and start this app again, which hands back again, in a loop.
    runtime = os.path.join(app, recovery.HERE, "runtime", recovery.PAYLOAD)
    current = updater.is_bootstrap(bootstrap)
    if (recovered or not (current and os.path.isfile(runtime))) and _settle_early_update(app):
        return      # nothing of the installation had been touched: settled here, no copier needed
    if current and not os.path.isfile(runtime):
        # bootstrap.exe would need this rescue copy: it could only start this app again (an older one
        # failed without a word and started nothing)
        _say_and_exit("An update of Uncle Farmer was interrupted, and the recovery copy it needs "
                      "(.recovery\\runtime\\UncleFarmer.exe) is missing, so it cannot be finished here. Your "
                      "files and the backups are kept in the .recovery folder: do not delete it, and send its "
                      "files to the developer.")
    if not recovered and current:
        try:
            subprocess.Popen([bootstrap, "--relaunch", str(os.getpid())], cwd=app, close_fds=True,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
            sys.exit(0)
        except OSError:
            pass
    text = ("An update of Uncle Farmer was interrupted and could not be finished. Your files and the "
            "backups are kept in the .recovery folder of %s. " % app)
    if current:
        text += "Start bootstrap.exe in that folder to try again"
    else:
        text += ("bootstrap.exe in that folder is missing or too old to repair it: copy bootstrap.exe from the "
                 "newest Uncle Farmer download into it, then start it")
    text += ", and send the files in .recovery to the developer if it keeps failing."
    _say_and_exit(text)


def _settle_early_update(app: str) -> bool:
    """An interrupted update that never reached the installation (a download or an unpacking: the journal
    has no entry) needs no copier: recover() only drops the staging folder and closes the journal, as
    bootstrap.exe's rescue copy would. True when that settled it; False when there is more to it (entries
    to put back), the journal can't be read, or recover() refuses: bootstrap.exe has to do it."""
    from . import update_recovery as recovery
    try:
        record = recovery.load(app)
        if record is None or record["entries"] or record["state"] in recovery.TERMINAL:
            return False
        recovery.recover(app)
    except (recovery.RecoveryError, OSError):
        import traceback
        recovery.log_error(app, traceback.format_exc())
        return False
    return not _unfinished_update(app)


def _say_and_exit(text: str) -> None:
    """The language is not loaded yet, and the window does not exist: a message box, which a screen
    reader reads, then the end of this copy."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Uncle Farmer", 0x10)     # MB_ICONERROR
    except (AttributeError, OSError):
        pass
    sys.exit(text)


def _start_logged(boot: Lifecycle) -> wx.App | None:
    """_start, with a failure written in bootup.log and told in a box, then raised again."""
    try:
        return _start(boot)
    except BaseException as e:
        boot.crashed(e)
        if isinstance(e, Exception):        # not Ctrl+C or an exit: those are meant
            _tell_crash(e, boot.path())
        raise


def _message_box(text: str, icon: int = 0x10) -> None:
    """A message box with the text: the window of the app isn't there to say it, and the exe has no
    console. A screen reader reads a box. Never an error itself."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Uncle Farmer", icon)     # 0x10 MB_ICONERROR, 0x40 MB_ICONINFORMATION
    except (AttributeError, OSError):
        pass


def _tell_crash(error: Exception, log: str) -> None:
    """The start failed: say it, and where the details are (a player who can't see the log folder
    otherwise gets a program that vanishes)."""
    try:
        from .i18n import _
        _message_box(_("Uncle Farmer couldn't start: {error}\n\nThe details are in {log}",
                       error="%s: %s" % (type(error).__name__, error), log=log))
    except Exception:       # saying so must not hide the error itself
        pass


def _tell_already_open() -> None:
    """A second copy that couldn't bring the open window forward: it would end without a word."""
    try:
        import json

        from . import i18n, paths
        from .i18n import _
        try:
            with open(paths.SETTINGS, encoding="utf-8-sig") as f:       # (a file saved in Notepad starts with a mark)
                i18n.load(str(json.load(f).get("language", "en")))
        except (OSError, ValueError, AttributeError):
            pass                # English
        _message_box(_("Uncle Farmer is already open, but its window couldn't be brought forward. Switch to it "
                       "with Alt+Tab or from the taskbar."), 0x40)
    except Exception:
        pass


def _about() -> str:
    from . import __version__, paths
    build = "packaged build" if paths.frozen() else "from source"
    return "Uncle Farmer %s, %s, Python %s" % (__version__, build, sys.version.split()[0])


def _start(boot: Lifecycle) -> wx.App | None:
    """Every stage up to the main loop, each in bootup.log; the window's own first checks and the
    END line come from MainFrame.first_run, once the loop runs. None: another copy is open."""
    from . import instance
    with boot.step("one copy only"):
        first = instance.acquire()
    if not first:
        boot.note("another Uncle Farmer is open: it is brought to the front and this copy ends")
        if not instance.focus_existing():
            boot.note("its window couldn't be brought forward: saying so")
            _tell_already_open()
        boot.end("not started (another copy is open)")
        return None
    from . import applog, filelock, settings
    with boot.step("hold the data files"):
        filelock.acquire_startup()
    with boot.step("settings"):
        config = settings.load_app()
    with boot.step("log settings"):
        applog.configure(config)
    from . import i18n
    with boot.step("results of runs that never ended", must=False):
        from . import stats
        stats.recover()        # a crash or a power cut: what those runs had earned goes into the results
    with boot.step("language"):
        i18n.load(config.get("language", "en"))
    with boot.step("game language"):
        from . import gamelang
        gamelang.warm()        # the game's own language back to English, read before the first look
    with boot.step("wx"):
        import wx
        app = wx.App(False)
        i18n.attach_wx(config.get("language", "en"))
    with boot.step("first-launch language"):
        _first_launch_language(config)
    with boot.step("main window"):
        from .gui.main import MainFrame
        frame = MainFrame()
        frame.Show()
        instance.mark_window(frame.GetHandle())     # what a second launch looks for (focus_existing)
    boot.note("main loop starting")
    return app


def _first_launch_language(config: dict[str, Any]) -> None:
    """Ask once, before building the main window so an accepted language applies immediately."""
    from . import i18n, settings
    from .i18n import _
    if config.get("language_prompted", True):
        return
    current = config.get("language", "en")
    offered = i18n.match_locale(i18n.system_locale())
    if offered is not None and offered[0] != current and current == settings.APP_DEFAULTS["language"]:
        import wx
        from .gui.common import modal
        code, name = offered
        with modal(wx.MessageDialog(None,
                   _("Your system language is supported. Would you like to use {language} in Uncle Farmer?", language=name),
                   _("Would you like to switch to {language}?", language=name),
                   wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)) as dialog:
            dialog.SetYesNoLabels(_("&Yes, switch language"), _("&No, keep current language"))
            if dialog.ShowModal() == wx.ID_YES:
                config["language"] = code
    config["language_prompted"] = True
    settings.save_app(config)
    if config.get("language", "en") != current:
        i18n.load(config["language"])
        i18n.attach_wx(config["language"])


def _finish(down: Lifecycle) -> None:
    """After the main loop: what the window's on_close didn't, then the END of teardown.log."""
    if not down.open:
        down.begin("the main loop ended without a close request from the window")
    else:
        down.note("main loop ended")
    from . import filelock, instance
    with down.step("release the data files", must=False):
        filelock.release_all()
    with down.step("release the one-copy lock", must=False):
        instance.release()
    from . import updater
    with down.step("hand the update to the paused copier", must=False):
        updater.finish_apply()
    down.end("closed")


if __name__ == "__main__":
    main()
