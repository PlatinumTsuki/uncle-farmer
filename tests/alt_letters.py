"""Finds the Alt letters used twice on what a player sees at once: a window, or a window's one tab
together with what stays around the tabs (the buttons at the bottom). Alt+letter can reach one
control only, so a repeated letter leaves the other out of reach or makes the focus go round."""

from __future__ import annotations

import datetime as dt
import os
import tempfile
import time
from collections.abc import Callable, Iterator
from typing import Any

import wx

ASSERTION: type[Exception] = getattr(wx, "wxAssertionError", RuntimeError)     # wx's "no handle left" error
LABELLED = (wx.CheckBox, wx.Button, wx.RadioButton, wx.StaticText, wx.StaticBox, wx.ToggleButton)


def letter_of(label: str) -> str | None:
    """The letter Alt reaches in a label: the one after the first single &."""
    text = label.replace("&&", "")
    at = text.find("&")
    return text[at + 1].lower() if 0 <= at < len(text) - 1 else None


def _walk(window: Any, found: list[str]) -> Iterator[Any]:
    """The notebooks under window, after noting the labels of everything else that is shown."""
    for child in window.GetChildren():
        if not child.IsShown():
            continue
        if isinstance(child, wx.Notebook):
            yield child
            continue
        if isinstance(child, LABELLED):
            found.append(child.GetLabel())
        yield from _walk(child, found)


def views(window: Any, name: str = "") -> Iterator[tuple[str, list[str]]]:
    """Every view of window: (where, the labels shown there). One per tab of each notebook, with
    the labels outside the notebook (the buttons at the bottom) added to each."""
    around: list[str] = []
    notebooks = list(_walk(window, around))
    if not notebooks:
        yield name or type(window).__name__, around
        return
    for nb in notebooks:
        for i in range(nb.GetPageCount()):
            for where, labels in views(nb.GetPage(i), "%s / %s" % (name or type(window).__name__, nb.GetPageText(i))):
                yield where, around + labels


def repeated(labels: list[str]) -> dict[str, list[str]]:
    """The letters two or more of the labels use, with the labels."""
    by_letter: dict[str, list[str]] = {}
    for label in labels:
        letter = letter_of(label)
        if letter is not None:
            by_letter.setdefault(letter, []).append(label)
    return {k: v for k, v in by_letter.items() if len(v) > 1}


def menu_labels(menu: Any) -> list[str]:
    """The labels of a menu's entries, without the keys after the tab."""
    return [item.GetItemLabel().split("\t")[0] for item in menu.GetMenuItems() if not item.IsSeparator()]


def windows(top: Any) -> dict[str, Callable[[], Any]]:
    """A way to build each window the player opens from the main one, by name."""
    from unclefarmer import chat as chat_feed, schedule, settings, shortcuts
    from unclefarmer.engine import plan as plans
    from unclefarmer.gui import (
        autopilot, bagmanager, buycollection, carryon, chain, changelog, chat, chat_filters, chores, common,
        contact, copyfrom, craftgear, crafting, dungeon, gathering, keyboard, market, messages, plan, potions,
        profile, results, schedules, scripts, setup, shortcutkeys, silencer, transfer, triggers, walk, xploss)

    def nothing(*_a: Any, **_k: Any) -> None:       # a game reader that sees nothing
        return None

    def saved(*_a: Any) -> bool:
        return True

    def asked(*_a: Any, **_k: Any) -> bool:
        return True
    # what the market and chat windows ask of the main window that opens them
    top.s = settings.load_app()
    top.runs, top.market_windows, top.chat_windows, top.messengers = {}, {}, {}, {}
    top.chats = {77: chat_feed.Feed(77)}
    top.run_errand, top.stop, top.say, top.cached = asked, asked, nothing, nothing

    def at(hour: int) -> dt.datetime:
        return dt.datetime(2026, 1, 1, hour)
    scheduler = schedule.Scheduler(os.path.join(tempfile.mkdtemp(), "schedules.json"))
    items = [("plan", "Wolves"), ("tool", "restock"), ("trigger", "after")]
    hero = settings.load_profile("Hero")
    new_plan = dict(plans.PLAN_DEFAULTS, name="Plan", spots=[], end={"how": "start"})
    return {
        "autopilot": lambda: autopilot.AutopilotDialog(top, "Hero", [], None),
        "bag manager": lambda: bagmanager.BagManagerDialog(top, "Hero"),
        "carry on": lambda: carryon.CarryOnDialog(top, ["Hero: Wolf Prairie"], 5),
        "chain": lambda: chain.ChainDialog(top, ["Hero"], ["Plan 1"]),
        "chain row": lambda: chain.AddRowDialog(top, ["Hero"], ["Plan 1"]),
        "changelog": lambda: changelog.ChangelogDialog(top, None),
        "chat settings": lambda: chat.ChatSettings(top, {}),
        "filter editor": lambda: chat_filters.FilterEditor(top, None),
        "filter manager": lambda: chat_filters.FilterManager(top, [], nothing, lambda _line: "", saved),
        "contact": lambda: contact.ContactDialog(top),
        "copy from": lambda: copyfrom.CopyFromDialog(top, ["A", "B"], [("combat", "Combat")]),
        "key": lambda: common.KeyDialog(top, "Attack", "1"),
        "gathering": lambda: gathering.GatheringDialog(top, "Hero", nothing),
        "keyboard": lambda: keyboard.KeyboardDialog(top, "Hero", 42),
        "messages": lambda: messages.MessagesDialog(top, {}),
        "results": lambda: results.ResultsDialog(top, "Hero", nothing),
        "script": lambda: scripts.ScriptDialog(top, ""),
        "settings": lambda: setup.SetupDialog(top, {}),
        "silencer": lambda: silencer.SilencerDialog(top, 42, "Hero", lambda: None, start_discovery=False),
        "trigger step": lambda: triggers.StepEditor(top, None),
        "walk to": lambda: walk.WalkDialog(top, nothing),
        "character": lambda: profile.ProfileDialog(top, "Hero"),
        "advanced": lambda: profile.AdvancedDialog(top, "Hero", hero),
        "daily chores": lambda: chores.ChoresDialog(top, "Hero"),
        "bounties": lambda: chores.BountiesDialog(top, "Hero"),
        "turret": lambda: chores.TargetDialog(top),
        "construction scan": lambda: chores.ConstructionScanDialog(top, True),
        "gem maker": lambda: crafting.GemMakerDialog(top, "Hero"),
        "gem breaker": lambda: crafting.GemBreakerDialog(top, "Hero"),
        "enhancer": lambda: crafting.EnhancerDialog(top, "Hero"),
        "potion maker": lambda: potions.PotionMakerDialog(top, "Hero"),
        "craft equipment": lambda: craftgear.CraftGearDialog(top, "Hero"),
        "dungeons": lambda: dungeon.DungeonDialog(top, "Hero", nothing),
        "plan": lambda: plan.PlanDialog(top, new_plan, nothing),
        "farming spot": lambda: plan.StepDialog(top, {}, nothing),
        "xp loser": lambda: xploss.XpLoserDialog(top, "Hero", nothing),
        "transfer": lambda: transfer.TransferDialog(top, ["Hero", "Bob"]),
        "shortcuts": lambda: shortcutkeys.ShortcutsDialog(top, shortcuts.defaults()),
        "buy collection": lambda: buycollection.BuyCollectionDialog(top, "Hero"),
        "schedules": lambda: schedules.SchedulesDialog(top, scheduler, items, lambda item: item[1], ["Hero"],
                                                       lambda: at(12)),
        "new schedule": lambda: schedules.EditScheduleDialog(top, items, lambda item: item[1], ["Hero"],
                                                             lambda: at(12)),
        "key catcher": lambda: shortcutkeys.KeyCatcher(top, "run_start"),
        "market": lambda: market.MarketFrame(top, 0, "someone"),
        "chat": lambda: chat.ChatFrame(top, 77, "Hero"),
    }


def main_views(frame: Any) -> list[tuple[str, list[str]]]:
    """What the main window shows at once (each tab, with the menu bar's titles) and each menu."""
    bar = frame.GetMenuBar()
    titles = [bar.GetMenuLabel(i) for i in range(bar.GetMenuCount())]
    out = [(where + " and the menu bar", labels + titles) for where, labels in views(frame, "main window")]
    for i, title in enumerate(titles):
        out.append(("menu " + title.replace("&", ""), menu_labels(bar.GetMenu(i))))
    for item in frame.context_menu.GetMenuItems():
        sub = item.GetSubMenu()
        if sub is not None:
            out.append(("context menu " + item.GetItemLabel().replace("&", ""), menu_labels(sub)))
    return out


def built(make: Callable[[], Any]) -> Any:
    """make(), tried again a few times: Windows sometimes has no handle left for a new window while other
    programs hold many (wx then says no HWND), and that has nothing to do with the labels."""
    for attempt in range(4):
        try:
            return make()
        except ASSERTION:
            if attempt == 3:
                raise
            wx.SafeYield()
            time.sleep(1 + attempt)


def window_views(top: Any, only: list[str] | None = None) -> list[tuple[str, list[str]]]:
    """Every view of every window (or of the ones named), as (where, labels)."""
    found: list[tuple[str, list[str]]] = []
    for name, make in windows(top).items():
        if only is not None and name not in only:
            continue
        window = built(make)
        try:
            found.extend((name + (": " + where.split(" / ", 1)[1] if " / " in where else ""), labels)
                         for where, labels in views(window))
        finally:
            window.Destroy()
            wx.SafeYield()
    return found


def clash_lines(found: list[tuple[str, list[str]]]) -> list[str]:
    """One line for each letter two or more labels of a view share."""
    return ["%s: Alt+%s is %s" % (where, letter.upper(), " and ".join(repr(u) for u in used))
            for where, labels in found for letter, used in sorted(repeated(labels).items())]


def open_main_window(monkeypatch: Any, folder: Any) -> Any:
    """The real main window, with no hotkey taken from the desktop, no start-up question and no game."""
    from conftest import returning
    from unclefarmer import paths, schedule
    from unclefarmer.gui import main
    monkeypatch.setattr(paths, "AGENT_RUN", str(folder / "run"))
    (folder / "run").mkdir()
    monkeypatch.setattr(schedule, "SCHEDULES", str(folder / "schedules.json"))

    def held(*_a: object) -> bool:
        return True
    monkeypatch.setattr(main.MainFrame, "RegisterHotKey", held)
    monkeypatch.setattr(main.MainFrame, "UnregisterHotKey", held)
    monkeypatch.setattr(main.MainFrame, "first_run", returning(None))
    return built(main.MainFrame)


def close_main_window(frame: Any) -> None:
    frame.destroyed = True
    frame._stop_timers()
    frame.Destroy()
    wx.SafeYield()


def every_view(code: str, folder: Any, monkeypatch: Any) -> list[tuple[str, list[str]]]:
    """All the views of the main window and of every window, in the language code ('en' or a catalog)."""
    from unclefarmer import i18n
    app = wx.GetApp() or wx.App(False)
    i18n.load(code)
    try:
        frame = open_main_window(monkeypatch, folder)
        try:
            found = main_views(frame)
        finally:
            close_main_window(frame)
        top = wx.Frame(None)
        try:
            found += window_views(top)
            found += popup_views()
        finally:
            top.Destroy()
            app.ProcessPendingEvents()
        return found
    finally:
        i18n.load("en")


# the popup menus that popup_actions() is given a list that is not written in the call itself:
# file -> the entries (msgids). A new one of those makes test_every_popup_menu_is_checked fail until it is added.
BUILT_ELSEWHERE: dict[str, list[str]] = {
    "plan.py": ["&Add", "&Edit", "Move &up", "Move do&wn", "&Remove"],
    "schedules.py": ["&Add", "&Edit", "Turn on or o&ff", "&History", "&Delete"],
    "triggers.py": ["&Edit", "Enable/&disable", "&Remove"],
    "bagmanager.py": [],            # the titles of the move buttons, which are no popup letters
}


def popup_menus() -> tuple[dict[str, list[str]], set[str]]:
    """The entries (msgids) of each popup menu written as a list in a popup_actions() call, by
    'file:line', and the files that call it with a list built elsewhere."""
    import ast
    import glob

    from unclefarmer import gui
    found: dict[str, list[str]] = {}
    elsewhere: set[str] = set()
    folder = os.path.dirname(gui.__file__)
    for path in sorted(glob.glob(os.path.join(folder, "**", "*.py"), recursive=True)):
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "popup_actions"):
                continue
            entries = node.args[1] if len(node.args) > 1 else None
            if not isinstance(entries, ast.List):
                elsewhere.add(os.path.basename(path))
                continue
            ids = [call.args[0].value for entry in entries.elts if isinstance(entry, ast.Tuple) and entry.elts
                   for call in ast.walk(entry.elts[0])
                   if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "_" and call.args
                   and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str)]
            found["%s:%d" % (os.path.basename(path), node.lineno)] = ids
    return found, elsewhere


def popup_views() -> list[tuple[str, list[str]]]:
    """Each popup menu as a view, in the language now loaded."""
    from unclefarmer.i18n import _
    found, _elsewhere = popup_menus()
    found.update({"%s (built apart)" % name: ids for name, ids in BUILT_ELSEWHERE.items()})
    return [("popup menu " + where, [_(msgid) for msgid in ids]) for where, ids in found.items()]
