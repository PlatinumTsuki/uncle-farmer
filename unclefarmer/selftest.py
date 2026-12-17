"""A check of a built (or source) copy without opening a window: UncleFarmer.exe --self-test <file>.

CI runs it on the freshly built folder before the build is uploaded: Nuitka finishing without an
error doesn't prove the exe starts, finds its libraries or reads its own data. Each check is one
line of the report; nothing is shown, no game is touched and nothing waits for input, so it can't
hang a build. The report goes to a file because the exe has no console (--windows-console-mode=
disable). The exit code is 0 only when every required check passed (1 when one failed, 2 when the
report itself couldn't be written).
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import traceback
import zipfile
from collections.abc import Callable
from typing import Any

from . import __version__, paths


def _imports() -> str:
    # the GUI library, without wx.App: no window, no message loop
    import certifi
    import numpy
    import pydantic
    import wx
    from . import jsonio
    ca = certifi.where()
    if not os.path.isfile(ca) or os.path.getsize(ca) <= 0:
        raise RuntimeError("certifi CA bundle missing at %s" % ca)
    if jsonio.loads(jsonio.dumps({"ok": [1, "é"]})) != {"ok": [1, "é"]}:
        raise RuntimeError("JSON round trip failed")
    gui: str = wx.VERSION_STRING
    return "wx %s, numpy %s, pydantic %s, certifi, json" % (gui, numpy.__version__, pydantic.VERSION)


def _native() -> str:
    from . import native
    dll = native.load()
    if dll is None:
        raise RuntimeError("the C map searches didn't load (unclefarmer/native/_routing-*.dll)")
    return "routing DLL ABI %d" % native.ABI


def _data() -> str:
    from . import atlas, knowledge
    npcs = len(knowledge.data().get("npcs", []))
    maps = len(atlas.maps())
    if not npcs or not maps:
        raise RuntimeError("data/ is empty: %d NPCs, %d maps" % (npcs, maps))
    return "%d NPCs, %d maps" % (npcs, maps)


def _translations() -> str:
    from . import i18n
    mo = os.path.join(paths.LANG, "ur", "LC_MESSAGES", "unclefarmer.mo")
    if not os.path.isfile(mo):
        raise RuntimeError("no compiled catalog at %s" % mo)
    i18n.load("ur")
    try:
        translated = i18n._("paused")
    finally:
        i18n.load("en")
    if translated == "paused":
        raise RuntimeError("the Roman Urdu catalog loaded but translates nothing")
    return "Roman Urdu catalog loads"


def _help_texts() -> str:
    """The help windows that show module docstrings (Help, Commands for trusted players; Script
    commands) and the guides the Help menu reads from docs/. A build made with -OO had no
    docstrings, and those windows came up empty."""
    from . import messages
    from .engine import script
    empty = [name for name, mod in (("messages", messages), ("engine.script", script)) if not (mod.__doc__ or "").strip()]
    if empty:
        raise RuntimeError("no help text in %s (docstrings stripped: built with -OO?)" % ", ".join(empty))
    missing = [n for n in ("USER_GUIDE.md", "GAME_GUIDE.md", "SCRIPTING.md")
               if not os.path.isfile(os.path.join(paths.DOCS, n))]
    if missing:
        raise RuntimeError("guides missing from %s: %s" % (paths.DOCS, ", ".join(missing)))
    return "trusted-player and script commands, 3 guides"


def _agent() -> str:
    if not os.path.isfile(paths.AGENT_JAR):
        raise RuntimeError("no game agent at %s" % paths.AGENT_JAR)
    try:
        with zipfile.ZipFile(paths.AGENT_JAR) as jar:
            manifest = jar.read("META-INF/MANIFEST.MF").decode("utf-8", errors="replace")
            if jar.testzip() is not None:
                raise RuntimeError("the game agent jar has a damaged entry")
            classes = sum(1 for name in jar.namelist() if name.endswith(".class"))
    except (zipfile.BadZipFile, KeyError, OSError) as e:      # an empty or cut-short file is not a jar
        raise RuntimeError("the game agent at %s isn't a usable jar: %s" % (paths.AGENT_JAR, e)) from e
    if "Premain-Class:" not in manifest or not classes:
        raise RuntimeError("the game agent jar has no Premain-Class or no classes (java can't load it)")
    return "%d bytes, %d classes" % (os.path.getsize(paths.AGENT_JAR), classes)


def checks() -> list[tuple[str, Callable[[], str], bool]]:
    """(name, check, required). The agent jar is gitignored in a source checkout (build_agent.py
    makes it), so there it is reported but not required."""
    return [("imports", _imports, True), ("native routing", _native, True), ("data", _data, True),
            ("translations", _translations, True), ("help texts", _help_texts, True),
            ("game agent", _agent, paths.frozen())]


def run(report_path: str) -> int:
    """Run every check, write the report (JSON) and return the exit code."""
    rows: list[dict[str, Any]] = []
    ok = True
    for name, check, required in checks():
        try:
            rows.append({"check": name, "ok": True, "detail": check(), "required": required})
        except Exception as e:      # every failure is a line of the report, not a crash
            rows.append({"check": name, "ok": False, "required": required,
                         "detail": "%s: %s" % (type(e).__name__, e),
                         "trace": traceback.format_exc(limit=3)})
            ok = ok and not required
    report = {"ok": ok, "version": __version__, "frozen": paths.frozen(), "app": paths.APP,
              "python": sys.version.split()[0], "checks": rows}
    try:
        folder = os.path.dirname(os.path.abspath(report_path))
        os.makedirs(folder, exist_ok=True)         # a report asked for in a folder not there yet
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
    except OSError as e:
        # no console in the exe: the exit code is all a build can see, and it must say "no report"
        with contextlib.suppress(Exception):         # (a closed or missing stderr is not a second failure)
            if sys.stderr:
                sys.stderr.write("self-test: can't write the report %s: %s\n" % (report_path, e))
        return 2
    return 0 if ok else 1
