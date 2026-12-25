"""The keys and the menu every list you edit answers to, written once.

Every window that has a list you add to, change, move or remove from declares what the list can do
(a list of `Act`) and `ListGestures` gives it the same keys and the same menu as every other list:

    Enter       the list's main action (edit, or what the list is for); so does a double click
    Delete      remove (the keypad's too)
    F2          rename
    Ctrl+N      add
    Alt+Up/Down move the entry up or down; Alt+Left/Right: to the list beside it
    Ctrl+Space  turn the entry on or off (plain Space is left to the control: it types into a
                list's search, and ticks a list of check boxes)
    Applications key or Shift+F10: a menu with EVERY action of the list and its key beside it

KEYS is the one table of the keys: changing a key is changing a line of it. Nothing here reads or
writes a file or knows a window's data: the windows' own handlers (`add`, `edit`, `move`, `remove`,
...) do the work and are the ones their buttons call, so a key can never do something its button
doesn't. What this adds is what was missing around them: a key that can't be used now says so
(instead of staying silent, or pressing the window's Save button by mistake), and a removal, a
move or a switch that worked is said aloud.

The keys are taken with one handler on the window (EVT_CHAR_HOOK), which looks at which list has the
focus: a list inside a dialog with a default button never sees Enter, the button does.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import wx

from .. import speech
from ..i18n import _, without_mark
from .common import ContextAction, first_selected, popup_actions, select_row, shortcut_label

Words = str | Callable[[], str]          # a text that may change while the window is open (a shortcut the player changed)
Shown = str | Callable[[], str | None] | None      # the key written in a menu: None means the list's own key

ROUTER = "_list_gestures_router"          # where a window keeps its router
REPEATING = ("up", "down", "left", "right")   # a held Alt+arrow goes on moving; a held Delete removes once


@dataclass(frozen=True)
class Key:
    """A key as the keyboard sends it, and as a menu shows it (never translated)."""
    code: int
    text: str
    ctrl: bool = False
    alt: bool = False
    shift: bool = False
    any_modifier: bool = False      # Enter and Delete have always worked with Shift, Ctrl or Alt held: they still do


KEYS: dict[str, tuple[Key, ...]] = {
    "add": (Key(ord("N"), "Ctrl+N", ctrl=True),),
    "edit": (Key(wx.WXK_RETURN, "Enter", any_modifier=True), Key(wx.WXK_NUMPAD_ENTER, "Enter", any_modifier=True)),
    "rename": (Key(wx.WXK_F2, "F2"),),
    "toggle": (Key(wx.WXK_SPACE, "Ctrl+Space", ctrl=True),),
    "up": (Key(wx.WXK_UP, "Alt+Up", alt=True),),
    "down": (Key(wx.WXK_DOWN, "Alt+Down", alt=True),),
    "left": (Key(wx.WXK_LEFT, "Alt+Left", alt=True),),
    "right": (Key(wx.WXK_RIGHT, "Alt+Right", alt=True),),
    "remove": (Key(wx.WXK_DELETE, "Delete", any_modifier=True), Key(wx.WXK_NUMPAD_DELETE, "Delete", any_modifier=True)),
}


def value(words: Words | Shown) -> str | None:
    return words() if callable(words) else words


def spoken(label: str) -> str:
    """An action's name as it is read out: without its Alt letter and the dots of a window that opens."""
    text = without_mark(label).strip()
    while text.endswith(("...", "\u2026")):
        text = text.removesuffix("...").removesuffix("\u2026").rstrip()
    return text


def say(text: str) -> None:
    speech.speak(text)


def focused() -> wx.Window | None:
    """The control that has the focus: the one place the tests stand in for."""
    return wx.Window.FindFocus()


# ---------------------------------------------------------------------------------------------- the rows
class Rows:
    """A list control as numbered rows, whatever kind of control it is."""

    def count(self) -> int:
        raise NotImplementedError

    def selected(self) -> int:
        """The chosen row, or -1."""
        raise NotImplementedError

    def select(self, row: int) -> None:
        raise NotImplementedError

    def text(self, row: int) -> str:
        raise NotImplementedError

    def hit(self, point: wx.Point) -> int:
        """The row under a point of the control, or -1."""
        raise NotImplementedError

    def announce(self, row: int) -> None:
        """Tell the window the row was chosen, as the control does when the player chooses it (the window
        shows something about the chosen row, and listens for that). Nothing to do when select() does."""


class BoxRows(Rows):
    """A wx.ListBox or wx.CheckListBox."""

    def __init__(self, box: wx.ListBox) -> None:
        self.box = box

    def count(self) -> int:
        return self.box.GetCount()

    def selected(self) -> int:
        i = self.box.GetSelection()
        return i if 0 <= i < self.box.GetCount() else -1

    def select(self, row: int) -> None:
        self.box.SetSelection(row)

    def text(self, row: int) -> str:
        return self.box.GetString(row)

    def hit(self, point: wx.Point) -> int:
        i = self.box.HitTest(point)
        return i if i != wx.NOT_FOUND else -1

    def announce(self, row: int) -> None:
        """SetSelection sends no event (the arrow keys and the mouse do): send the one they send."""
        event = wx.CommandEvent(wx.wxEVT_LISTBOX, self.box.GetId())
        event.SetEventObject(self.box)
        event.SetInt(row)
        event.SetString(self.box.GetString(row))
        self.box.GetEventHandler().ProcessEvent(event)


class ReportRows(Rows):
    """A wx.ListCtrl in report view: a row's text is its columns, one after the other."""

    def __init__(self, view: wx.ListCtrl) -> None:
        self.view = view

    def count(self) -> int:
        return self.view.GetItemCount()

    def selected(self) -> int:
        return first_selected(self.view)

    def select(self, row: int) -> None:
        select_row(self.view, row)

    def text(self, row: int) -> str:
        cells = [self.view.GetItem(row, c).GetText() for c in range(max(1, self.view.GetColumnCount()))]
        return ", ".join(cell for cell in cells if cell)

    def hit(self, point: wx.Point) -> int:
        row, _flags = self.view.HitTest(point)
        return row if row != wx.NOT_FOUND else -1


def rows_of(control: wx.ListBox | wx.ListCtrl) -> Rows:
    return ReportRows(control) if isinstance(control, wx.ListCtrl) else BoxRows(control)


# ---------------------------------------------------------------------------------------------- the actions
@dataclass(frozen=True)
class Act:
    """One thing a list can do.

    kind     "add", "edit", "rename", "toggle", "up", "down", "left", "right", "remove" (the keys of
             KEYS), or "" for an action of this list alone, which has no key of its own
    label    the menu's entry, translated, with its Alt letter (a text, or a function giving one
             that can change); "..." is added after it when opens is set
    run      what it does: the window's own handler, the one its button calls. It may return False
             when nothing was done (a question answered No, a save that failed): nothing is then said
    can      False while the action can't be done even with a row chosen (the window is busy)
    needs_row  the action works on the chosen row (not so for add, nor for an action that stands alone)
    shown    the key to write in the menu, when it is not the one in KEYS (the main window's plan
             list shows the keys the player gave its actions); "" shows none
    bound    False: the key is the window's own (a menu shortcut), so it is only written in the menu
    enter    Enter and a double click do this action (when the list has no "edit")
    also     other kinds whose keys do this too (the Silencer moves a sound with Enter and Alt+Right)
    state    for a "toggle": whether the row is on now, so the change can be said
    menu     False: not in the menu (only a name for "can't be used now")
    moves_focus  the action takes the focus to another control (the Silencer's Add goes to the Sound ID box,
             the market's Search to its results): the menu then doesn't give the focus back to the list
    silent   the action says what it did itself, or says something else than its kind's sentence ("Removed")
             would (the Disabled items window's Keep disabled leaves an item off, it doesn't remove it), and may
             do so a moment later, once the list has moved on (a line said at once would be cut by the screen
             reader reading the item it moved to): nothing more is said after it
    """
    kind: str
    label: Words
    run: Callable[[], object]
    opens: bool = False
    can: Callable[[], bool] | None = None
    needs_row: bool | None = None
    shown: Shown = None
    bound: bool = True
    enter: bool = False
    also: tuple[str, ...] = ()
    state: Callable[[int], bool | None] | None = None
    menu: bool = True
    moves_focus: bool = False
    silent: bool = False

    def kinds(self) -> tuple[str, ...]:
        """The kinds of key that do this action, the first being the one the menu shows."""
        out: list[str] = []
        if self.bound and self.kind in KEYS:
            out.append(self.kind)
        if self.enter and "edit" not in out:
            out.append("edit")
        out.extend(k for k in self.also if k not in out)
        return tuple(out)

    @property
    def on_row(self) -> bool:
        return self.needs_row if self.needs_row is not None else self.kind != "add"

    def name(self) -> str:
        return spoken(value(self.label) or "")


def the_menu_label(act: Act) -> str:
    """The entry's text, with its Alt letter and its dots, without a key."""
    label = value(act.label) or ""
    return label + "..." if act.opens and not label.endswith(("...", "\u2026")) else label


# ---------------------------------------------------------------------------------------------- one list
class ListGestures:
    """The keys, the menu and the double click of one list.

    size         the number of rows the window's own data has, when it can differ from the control's
                 for a moment; a row past it counts as no row chosen
    hold_enter   Enter with nothing to act on is kept (and said) instead of going to the window's
                 default button: for a window whose Save button Enter must not press by mistake
    empty_enter  what Enter does when nothing is chosen (the plans list: a new plan)
    strict       Enter and Delete only with no Shift, Ctrl or Alt (the Silencer's choice)

    When its menu closes the focus goes back to the list, unless the action chosen took it elsewhere on
    purpose (Act.moves_focus).
    """

    def __init__(self, control: wx.ListBox | wx.ListCtrl, acts: Sequence[Act], *, size: Callable[[], int] | None = None,
                 hold_enter: bool = False, empty_enter: Callable[[], object] | None = None, strict: bool = False,
                 window: wx.Window | None = None) -> None:
        self.control = control
        self.rows = rows_of(control)
        self.acts = list(acts)
        self.size = size
        self.hold_enter = hold_enter
        self.empty_enter = empty_enter
        self.strict = strict
        self.focus_taken = False                    # an action of the menu now open took the focus elsewhere
        self.bound: dict[str, Act] = {}
        for act in self.acts:
            for kind in act.kinds():
                self.bound.setdefault(kind, act)
        control.Bind(wx.EVT_CONTEXT_MENU, self.on_menu)
        if isinstance(control, wx.ListCtrl):
            control.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self.activate)
        else:
            control.Bind(wx.EVT_LISTBOX_DCLICK, self.activate)
        router_of(window or control.GetTopLevelParent()).add(self)

    # ------------------------------------------------------------------ what can be done
    def alive(self) -> bool:
        return bool(self.control) and not self.control.IsBeingDeleted()

    def count(self) -> int:
        n = self.rows.count()
        return min(n, self.size()) if self.size is not None else n

    def chosen(self) -> int:
        """The chosen row, or -1 when none is (or the control shows a row the data doesn't have)."""
        row = self.rows.selected()
        return row if 0 <= row < self.count() else -1

    def available(self, act: Act) -> bool:
        if not self.alive() or not self.control.IsEnabled() or not self.control.IsShown():
            return False                        # (a list the player can't see has no keys either)
        row = self.chosen()
        if act.on_row and row < 0:
            return False
        if act.kind == "up" and row < 1:
            return False
        if act.kind == "down" and row >= self.count() - 1:
            return False
        return act.can() if act.can is not None else True

    # ------------------------------------------------------------------ the keys
    def kind_of(self, event: wx.KeyEvent) -> str | None:
        code = event.GetKeyCode()
        for kind, keys in KEYS.items():
            for key in keys:
                if key.code != code:
                    continue
                if key.any_modifier and not self.strict:
                    return kind
                if (key.ctrl, key.alt, key.shift) == (event.ControlDown(), event.AltDown(), event.ShiftDown()) \
                        and not event.MetaDown():
                    return kind
        return None

    def on_key(self, event: wx.KeyEvent) -> None:
        """The key is this list's, or it is left alone (event.Skip())."""
        kind = self.kind_of(event)
        act = self.bound.get(kind) if kind else None
        if kind is None or act is None:
            event.Skip()
            return
        if event.IsAutoRepeat() and kind not in REPEATING:
            return                                  # a key held down acts once
        if not self.available(act):
            if kind == "edit" and self.empty_enter is not None and self.chosen() < 0 and self.alive():
                self.empty_enter()                  # nothing chosen: what Enter has always done there
            elif kind == "edit" and not self.hold_enter:
                event.Skip()                        # nothing to edit: Enter is the window's own
            else:
                self.cannot(act)
            return
        self.invoke(act)

    def cannot(self, act: Act) -> None:
        say(_("{action} can't be used now.", action=act.name()))

    def activate(self, event: wx.CommandEvent) -> None:
        """A double click, or Enter on a report list the control handles itself."""
        act = self.bound.get("edit")
        if act is None:
            event.Skip()
        else:
            self.invoke(act)

    # ------------------------------------------------------------------ doing it
    def invoke(self, act: Act) -> bool:
        """Do an action as its key or its menu entry asks: said when it can't be done, and its result said."""
        if not self.available(act):
            self.cannot(act)
            return False
        row, before = self.chosen(), self.count()
        item = self.rows.text(row) if row >= 0 else ""
        was = act.state(row) if act.state is not None and row >= 0 else None
        answered = speech.answers
        result = act.run()
        if result is False or not self.alive():
            return False
        if act.moves_focus:
            self.focus_taken = True
        if act.silent or speech.answers != answered:
            self.keep_place(act, row, before)
            return True                             # the window said what happened itself (not a bot's line: those aren't answers)
        self.say_result(act, row, before, item, was)
        return True

    def choose(self, row: int) -> None:
        """Choose a row as the player does with the arrow keys or the mouse: what the window shows about the
        chosen entry (a summary beside the list, the details of an item) follows, as it does for them."""
        self.rows.select(row)
        self.rows.announce(row)

    def keep_place(self, act: Act, row: int, before: int) -> None:
        """After a removal the list stays where it was: the next entry, or the last one."""
        if act.kind == "remove" and 0 <= row < before and 0 < self.rows.count() < before:
            self.choose(min(row, self.rows.count() - 1))

    def say_result(self, act: Act, row: int, before: int, item: str, was: bool | None) -> None:
        now = self.count()
        if act.kind == "remove" and now < before:
            self.keep_place(act, row, before)
            text = _("Removed: {item}.", item=item)
            say((text + " " + _("The list is empty.")) if now == 0 else text)
            return
        at = self.chosen()
        if act.kind in ("up", "down") and at == row + (-1 if act.kind == "up" else 1):
            say(_("Moved to place {n} of {total}: {item}.", n=at + 1, total=now, item=self.rows.text(at)))
        elif act.kind == "toggle" and act.state is not None and at >= 0:
            on = act.state(at)
            if on is not None and on != was:
                now_text = self.rows.text(at)
                say(_("Turned on: {item}.", item=now_text) if on else _("Turned off: {item}.", item=now_text))

    # ------------------------------------------------------------------ the menu
    def key_text(self, act: Act) -> str:
        shown = value(act.shown)
        if shown is not None:
            return shown
        kinds = act.kinds()
        return KEYS[kinds[0]][0].text if kinds else ""

    def entries(self) -> list[ContextAction]:
        """The menu: every action of the list, with its key, greyed when it can't be done now."""
        return [(shortcut_label(the_menu_label(act), self.key_text(act)), self.entry(act), self.available(act))
                for act in self.acts if act.menu]

    def entry(self, act: Act) -> Callable[[wx.CommandEvent], object]:
        return lambda _event: self.invoke(act)

    def labels(self) -> list[str]:
        """The menu's entries without their keys, as the Alt-letter checks read them."""
        return [the_menu_label(act) for act in self.acts if act.menu]

    def on_menu(self, event: wx.ContextMenuEvent) -> None:
        if not self.alive():
            return
        position = event.GetPosition()
        if position != wx.DefaultPosition:
            row = self.rows.hit(self.control.ScreenToClient(position))
            if row >= 0:
                self.choose(row)
        entries = self.entries()
        if not any(enabled for _label, _handler, enabled in entries):
            # a menu with every entry greyed is a dead end for a screen reader: say why
            first = next((act for act in self.acts if act.menu), None)
            say(_("The list is empty.") if self.rows.count() == 0 or first is None else
                _("{action} can't be used now.", action=first.name()))
            return
        self.focus_taken = False
        popup_actions(self.control, entries, restore_focus=False)       # (the handlers run inside it)
        if not self.focus_taken and self.alive():
            self.control.SetFocus()                 # back on the list, unless the entry chosen put it elsewhere on purpose


# ---------------------------------------------------------------------------------------------- one window
class Router:
    """The keys of every list of one window, taken in one place: the list that has the focus decides."""

    def __init__(self, window: wx.Window) -> None:
        self.window = window
        self.lists: list[ListGestures] = []
        window.Bind(wx.EVT_CHAR_HOOK, self.on_char_hook)
        window.Bind(wx.EVT_WINDOW_DESTROY, self.on_destroy)

    def add(self, gestures: ListGestures) -> None:
        self.lists.append(gestures)

    def on_char_hook(self, event: wx.KeyEvent) -> None:
        focus = focused()
        for gestures in self.lists:
            if focus is not None and gestures.control is focus and gestures.alive():
                gestures.on_key(event)
                return
        event.Skip()

    def on_destroy(self, event: wx.WindowDestroyEvent) -> None:
        if event.GetEventObject() is self.window:
            self.lists.clear()                      # nothing of the window is kept alive by its lists
        event.Skip()


def router_of(window: wx.Window) -> Router:
    router: Router | None = getattr(window, ROUTER, None)
    if router is None:
        router = Router(window)
        setattr(window, ROUTER, router)
    return router


def lists_in(window: wx.Window) -> list[ListGestures]:
    """The lists of a window that have the common keys (a list whose control is gone is left out)."""
    router: Router | None = getattr(window, ROUTER, None)
    return [g for g in router.lists if g.alive()] if router is not None else []


def gestures_of(control: wx.Window) -> ListGestures | None:
    """The common keys of one list control, or None when it has none."""
    router: Router | None = getattr(control.GetTopLevelParent(), ROUTER, None)
    return next((g for g in router.lists if g.control is control), None) if router is not None else None
