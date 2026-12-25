"""Finds the Alt letters used twice on what a player sees at once: a window, or a window's one tab
together with what stays around the tabs (the buttons at the bottom). Alt+letter can reach one
control only, so a repeated letter leaves the other out of reach or makes the focus go round."""

from __future__ import annotations

import ast
import datetime as dt
import os
import tempfile
import time
from collections.abc import Callable, Iterator
from typing import Any

import wx
from alt_rules import ampersand_problem, free_letters, letter_of
from alt_sources import msgid_of, popup_calls

ASSERTION: type[Exception] = getattr(wx, "wxAssertionError", RuntimeError)     # wx's "no handle left" error
# what carries a label Alt reads (a RadioBox: its title and each of its choices)
LABELLED = (wx.CheckBox, wx.Button, wx.RadioButton, wx.StaticText, wx.StaticBox, wx.ToggleButton, wx.RadioBox)
# what lists entries that are text, not labels: an & in one shows as it is and gives no letter
ENTRIES = (wx.Choice, wx.ComboBox, wx.ListBox, wx.CheckListBox)


# the buttons wx and our windows label as the standard ones (OK renamed Save, Cancel, Close...): no Alt letter is asked of them
STANDARD_IDS = (wx.ID_OK, wx.ID_CANCEL, wx.ID_CLOSE, wx.ID_APPLY, wx.ID_YES, wx.ID_NO, wx.ID_HELP)
# what a player ticks or presses: the controls whose label the Alt-letter report looks at
BOXES = (wx.CheckBox, wx.Button, wx.RadioButton, wx.ToggleButton)


class Box(str):
    """The label of a check box or a button, as a string in every way: it tells the Alt-letter report (alt_survey.py,
    lettering_report) which labels are a box's or a button's, among the menu entries and the texts of fields."""


def labels_of(control: Any) -> list[str]:
    """The labels a control gives: its own, and for a RadioBox each of its choices too (they have Alt letters).
    The label of a check box or of a button that is not a standard one comes as a Box."""
    if isinstance(control, wx.RadioBox):
        return [control.GetLabel(), *(control.GetString(i) for i in range(control.GetCount()))]
    if isinstance(control, BOXES) and control.GetId() not in STANDARD_IDS:
        return [Box(control.GetLabel())]
    return [control.GetLabel()]


def entries_with_ampersand(window: Any) -> list[str]:
    """The entries of the window's lists and choices (below it, hidden ones too) that look like a label with a
    letter: the & of a list entry is shown as it is, so the player would see '&Hello' and no Alt letter."""
    found: list[str] = []
    for child in window.GetChildren():
        if isinstance(child, ENTRIES):
            found.extend(text for text in (child.GetString(i) for i in range(child.GetCount()))
                         if letter_of(text) is not None)
        found.extend(entries_with_ampersand(child))
    return found


def _walk(window: Any, found: list[str], hidden: list[str] | None = None) -> Iterator[Any]:
    """The notebooks under window, after noting the labels of everything else that is shown (and, in hidden when
    it is given, those of everything that is hidden: a box the window shows only in some state)."""
    for child in window.GetChildren():
        if not child.IsShown():
            if hidden is not None:
                hidden.extend(_every_label(child))
            continue
        if isinstance(child, wx.Notebook):
            yield child
            continue
        if isinstance(child, LABELLED):
            found.extend(labels_of(child))
        if not isinstance(child, wx.RadioBox):           # its own buttons are the choices labels_of() gave
            yield from _walk(child, found, hidden)


def _every_label(window: Any) -> list[str]:
    """The labels of a window and of everything under it, shown or not."""
    found = labels_of(window) if isinstance(window, LABELLED) else []
    if not isinstance(window, wx.RadioBox):
        for child in window.GetChildren():
            found.extend(_every_label(child))
    return found


def views(window: Any, name: str = "", hidden: list[str] | None = None) -> Iterator[tuple[str, list[str]]]:
    """Every view of window: (where, the labels shown there). One per tab of each notebook, with the labels outside
    the notebook (the buttons at the bottom) and the notebook's tab titles added to each: a title with an & is
    an Alt letter of the page too. hidden, when given, collects the labels of what is hidden."""
    around: list[str] = []
    notebooks = list(_walk(window, around, hidden))
    if not notebooks:
        yield name or type(window).__name__, around
        return
    for nb in notebooks:
        titles = [nb.GetPageText(i) for i in range(nb.GetPageCount())]
        for i in range(nb.GetPageCount()):
            for where, labels in views(nb.GetPage(i), "%s / %s" % (name or type(window).__name__, titles[i]), hidden):
                yield where, around + titles + labels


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
        contact, copyfrom, craftgear, crafting, disabled, dungeon, gathering, keyboard, market, messages, plan, potions,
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
        "disabled items": lambda: disabled.DisabledDialog(top, scheduler, lambda: at(12)),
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


def list_menu_views(name: str, window: Any) -> list[tuple[str, list[str]]]:
    """The menu of every list of the window that has the common keys (unclefarmer/gui/listgestures.py), as a
    view each: the entries of a list's menu are read from the list itself, so a new list or a new entry
    is looked at without being written down here."""
    from unclefarmer.gui import listgestures
    return [("list menu %s: %s" % (name, g.control.GetName() or type(g.control).__name__), g.labels())
            for g in listgestures.lists_in(window)]


def main_views(frame: Any) -> list[tuple[str, list[str]]]:
    """What the main window shows at once (each tab, with the menu bar's titles) and each menu."""
    bar = frame.GetMenuBar()
    titles = [bar.GetMenuLabel(i) for i in range(bar.GetMenuCount())]
    out = [(where + " and the menu bar", labels + titles) for where, labels in views(frame, "main window")]
    out += list_menu_views("main window", frame)
    for i, title in enumerate(titles):
        out.append(("menu " + title.replace("&", ""), menu_labels(bar.GetMenu(i))))
    # the game's menu itself: its submenus' titles and its own command (the Alt letters of the first level)
    out.append(("context menu", menu_labels(frame.context_menu)))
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


def named(name: str, where: str) -> str:
    """A view's name for window name: 'name' for a window with one view, 'name: tab' for one of its tabs."""
    return name + (": " + where.split(" / ", 1)[1] if " / " in where else "")


def window_views(top: Any, only: list[str] | None = None, extra: dict[str, Callable[[], Any]] | None = None,
                 inspect: Callable[[str, Any], list[tuple[str, list[str]]]] | None = None
                 ) -> list[tuple[str, list[str]]]:
    """Every view of every window (or of the ones named), as (where, labels). extra: more windows to build, by
    name (a name windows() has is refused). inspect(name, window), when given, is called with each built window
    before it is destroyed and gives more views (the window in another state)."""
    makers = windows(top)
    for name, make in (extra or {}).items():
        if name in makers:
            raise ValueError("two windows are called %r: windows() and the extra ones" % name)
        makers[name] = make
    found: list[tuple[str, list[str]]] = []
    for name, make in makers.items():
        if only is not None and name not in only:
            continue
        window = built(make)
        try:
            found.extend((named(name, where), labels) for where, labels in views(window))
            found.extend(list_menu_views(name, window))
            if inspect is not None:
                found.extend(inspect(name, window))
        finally:
            window.Destroy()
            wx.SafeYield()
    return found


def clash_lines(found: list[tuple[str, list[str]]]) -> list[str]:
    """One line for each letter two or more labels of a view share, with the letters each of them could take
    instead (those of its own words that no label of the view uses)."""
    lines: list[str] = []
    for where, labels in found:
        used = {letter for letter in map(letter_of, labels) if letter is not None}
        for letter, labels_using in sorted(repeated(labels).items()):
            hints = "; ".join("%r could use %s" % (label, ", ".join(free_letters(label, used)) or "no free letter")
                              for label in labels_using)
            lines.append("%s: Alt+%s is %s (%s)" % (where, letter.upper(), " and ".join(repr(u) for u in labels_using),
                                                    hints))
    return lines


def ampersand_lines(found: list[tuple[str, list[str]]]) -> list[str]:
    """One line for each label of a view whose & gives no letter, or more than one (see alt_rules)."""
    return sorted({"%s: %r %s" % (where, label, problem) for where, labels in found for label in labels
                   for problem in [ampersand_problem(label)] if problem})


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


# the popup menus that popup_actions() is given a list that is not written in the call itself:
# file -> the entries (msgids). A new one of those makes test_every_popup_menu_is_checked fail until it is added.
BUILT_ELSEWHERE: dict[str, list[str]] = {
    "listgestures.py": [],          # every list's menu: read from the lists themselves (list_menu_views)
}


def popup_menus() -> tuple[dict[str, list[str]], set[str]]:
    """The entries (msgids) of each popup menu written as a list in a popup_actions() call, by
    'file:line', and the files that call it with a list built elsewhere."""
    found: dict[str, list[str]] = {}
    elsewhere: set[str] = set()
    for path, node in popup_calls():
        entries = node.args[1] if len(node.args) > 1 else None
        if not isinstance(entries, ast.List):
            elsewhere.add(os.path.basename(path))
            continue
        ids = [msgid for entry in entries.elts if isinstance(entry, ast.Tuple) and entry.elts
               for msgid in map(msgid_of, ast.walk(entry.elts[0])) if msgid is not None]
        found["%s:%d" % (os.path.basename(path), node.lineno)] = ids
    return found, elsewhere


def popup_views() -> list[tuple[str, list[str]]]:
    """Each popup menu as a view, in the language now loaded."""
    from unclefarmer.i18n import _
    found, _elsewhere = popup_menus()
    found.update({"%s (built apart)" % name: ids for name, ids in BUILT_ELSEWHERE.items()})
    return [("popup menu " + where, [_(msgid) for msgid in ids]) for where, ids in found.items()]
