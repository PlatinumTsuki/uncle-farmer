"""What the program's source says about Alt letters, read as text with ast (nothing is imported or run): the
lettered strings, the menus built by hand, the buttons of the message boxes, the popup_actions() menus and the
lists, so that the survey in alt_survey.py can tell what it has not seen. The source is parsed and walked once
per process (source())."""

from __future__ import annotations

import ast
import functools
import glob
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from alt_rules import letter_of

MESSAGE_LABELS = {"SetYesNoLabels", "SetYesNoCancelLabels", "SetOKCancelLabels", "SetOKLabel", "SetCancelLabel",
                  "SetYesLabel", "SetNoLabel", "SetHelpLabel"}
LIST_CLASSES = {"ListGestures"}        # what gives a list its keys and its menu (the menu is read from the window)
# the calls a menu entry's text goes through on its way into the menu: any other call that holds a _() is a
# message (an error, a status line), not an entry
ENTRY_CALLS = {"Append", "AppendCheckItem", "AppendRadioItem", "AppendSubMenu", "Insert", "Prepend", "opens",
               "shortcut_label"}
MOST_WAYS = 16          # a menu function that can go more ways than this is split in smaller ones


def source_root() -> str:
    import unclefarmer
    return os.path.dirname(unclefarmer.__file__)


def msgid_of(node: ast.AST) -> str | None:
    """The text of a call like _("Text") or N_("Text"), or None for any other node."""
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("_", "N_") and node.args
            and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
        return node.args[0].value
    return None


def call_name(node: ast.AST) -> str:
    """The name a call goes by (print() and obj.print() are both 'print'), or '' for any other node."""
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            return func.attr
    return ""


def appends_to_a_menu(node: ast.AST) -> bool:
    """menu.Append(wx.ID_ANY, ...): an entry added to a wx.Menu."""
    return (isinstance(node, ast.Call) and call_name(node) == "Append" and bool(node.args)
            and ast.unparse(node.args[0]) == "wx.ID_ANY")


# ------------------------------------------------------------------------ the entries of a menu built by hand
Way = tuple[str, ...]


def unique(ways: Iterable[Way]) -> list[Way]:
    return list(dict.fromkeys(ways))


def alternatives(node: ast.AST) -> list[Way]:
    """The menu entries (msgids) a piece of a function gives, one tuple for each way it can go: the two branches of a
    conditional expression or of an if are alternatives, as the menu shows only one of them at a time. A _() that
    is not on its way into the menu (an argument of any call but those of ENTRY_CALLS, or the body of a lambda
    or of a function inside) is no entry."""
    msgid = msgid_of(node)
    if msgid is not None:
        return [(msgid,)]
    if isinstance(node, (ast.Lambda, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [()]
    if isinstance(node, ast.Call) and call_name(node) not in ENTRY_CALLS:
        return [()]
    if isinstance(node, ast.IfExp):
        return unique(alternatives(node.body) + alternatives(node.orelse))
    if isinstance(node, ast.If):
        return unique(entry_ways_of(node.body) + entry_ways_of(node.orelse))
    return entry_ways_of(ast.iter_child_nodes(node))


def entry_ways_of(nodes: Iterable[ast.AST]) -> list[Way]:
    """The entries of statements or expressions one after the other, in each way they can go."""
    ways: list[Way] = [()]
    for node in nodes:
        ways = unique(a + b for a in ways for b in alternatives(node))
        if len(ways) > MOST_WAYS:
            raise ValueError("a menu function goes more than %d ways (alt_sources.MOST_WAYS): split its menu in "
                             "smaller functions so that each has fewer conditional entries" % MOST_WAYS)
    return ways


def entry_ways(function: ast.FunctionDef | ast.AsyncFunctionDef) -> list[Way]:
    """The ways a function's menu can be, as the tuples of the entries it holds (an empty way is left out)."""
    return [way for way in entry_ways_of(function.body) if way]


# ------------------------------------------------------------------------ one read of the whole source
@dataclass
class Frame:
    """What a function holds, to tell a menu it builds and pops up."""
    popup: bool = False
    appends: bool = False


@dataclass
class Source:
    """The program's source, read once: the calls by the name they go by (with the file each is in), the lists it
    gives the common keys and menu to (by 'file:line': the class they are made in) and the functions that build
    a menu entry by entry and pop it up."""
    calls: dict[str, list[tuple[str, ast.Call]]] = field(default_factory=lambda: dict[str, list[tuple[str, ast.Call]]]())
    lists: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    menus: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = field(
        default_factory=lambda: dict[str, ast.FunctionDef | ast.AsyncFunctionDef]())

    def read(self, path: str, tree: ast.Module) -> None:
        """Walk a file once (with a stack, a deep expression cannot run out of recursion), carrying down the class
        a node is in and the function it belongs to."""
        functions: list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, Frame]] = []
        todo: list[tuple[ast.AST, str, Frame | None]] = [(tree, "", None)]
        while todo:
            node, cls, frame = todo.pop()
            if isinstance(node, ast.ClassDef):
                cls = node.name
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                frame = Frame()
                functions.append((node, frame))
            if isinstance(node, ast.Call):
                self.note_call(path, node, cls, frame)
            todo.extend((child, cls, frame) for child in ast.iter_child_nodes(node))
        for function, frame in sorted(functions, key=lambda held: held[0].lineno):
            if frame.popup and frame.appends:
                where = "%s: %s" % (path, function.name)
                self.menus[where if where not in self.menus else "%s:%d" % (where, function.lineno)] = function

    def note_call(self, path: str, node: ast.Call, cls: str, frame: Frame | None) -> None:
        name = call_name(node)
        self.calls.setdefault(name, []).append((path, node))
        if name in LIST_CLASSES:
            self.lists["%s:%d" % (path, node.lineno)] = cls
        if frame is not None:
            frame.popup = frame.popup or name == "PopupMenu"
            frame.appends = frame.appends or appends_to_a_menu(node)


@functools.cache
def source() -> Source:
    """Every .py file of the program, parsed and read once."""
    root = source_root()
    found = Source()
    for path in sorted(glob.glob(os.path.join(root, "**", "*.py"), recursive=True)):
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        found.read(os.path.relpath(path, root).replace(os.sep, "/"), tree)
    return found


def lettered_msgids() -> list[tuple[str, str]]:
    """Every _("...") and N_("...") of the program whose text has an Alt letter, as (text, 'file:line')."""
    found: list[tuple[str, str]] = []
    for name in ("_", "N_"):
        for path, node in source().calls.get(name, []):
            msgid = msgid_of(node)
            if msgid is not None and letter_of(msgid) is not None:
                found.append((msgid, "%s:%d" % (path, node.lineno)))
    return found


def plain_msgids() -> list[str]:
    """Every _("...") and N_("...") text of the program that has no Alt letter (no &, or only && for a visible &)."""
    found: set[str] = set()
    for name in ("_", "N_"):
        for _path, node in source().calls.get(name, []):
            msgid = msgid_of(node)
            if msgid is not None and letter_of(msgid) is None:
                found.add(msgid)
    return sorted(found)


def field_msgids() -> list[str]:
    """Every _("...") and N_("...") text of the program that has a {field} and words of its own ("{card} ({n} in the
    bag)"): a label built from a name of the game or of a player, to which no Alt letter can be given (no & may go
    into such a text)."""
    found: set[str] = set()
    for name in ("_", "N_"):
        for _path, node in source().calls.get(name, []):
            msgid = msgid_of(node)
            if msgid is not None and "{" in msgid and sum(c.isalpha() for c in re.sub(r"\{[^{}]*\}", "", msgid)) >= 6:
                found.add(msgid)
    return sorted(found)


def menu_views(where: str, ways: list[Way]) -> dict[str, list[str]]:
    """The views of one menu function: the menu itself when it is always the same, else one view for each way it
    can be, named after the entries that set it apart (or, for a way with none of its own, those it lacks)."""
    found: dict[str, list[str]] = {}
    for number, way in enumerate(ways, 1):
        name = where
        if len(ways) > 1:
            others = [set(other) for other in ways if other != way]
            apart = [entry for entry in way if any(entry not in other for other in others)]
            lacks = list(dict.fromkeys(entry for other in ways for entry in other if entry not in way))
            name = "%s (%s)" % (where, " / ".join(apart) if apart else "without " + " / ".join(lacks))
        found[name if name not in found else "%s [%d]" % (name, number)] = list(way)
    return found


def hand_menus() -> dict[str, list[str]]:
    """The menus a function builds entry by entry and pops up (menu.Append(wx.ID_ANY, ...) then PopupMenu), by
    'file: function': the entries (msgids) it gives. A menu that is not always the same (the entry that is one
    or the other, an entry that is there or not) is one view for each way it can be, named after the entries that
    differ. popup_actions() menus are read by alt_letters.popup_menus()."""
    found: dict[str, list[str]] = {}
    for where, function in source().menus.items():
        found.update(menu_views(where, entry_ways(function)))
    return found


def message_boxes() -> dict[str, list[str]]:
    """The buttons a message box gets from us (SetYesNoLabels(_("&Yes"), _("&No")) and the like), by 'file:line': the
    texts. The boxes that keep Windows' own buttons (wx.MessageBox) have no label of ours."""
    found: dict[str, list[str]] = {}
    for name in sorted(MESSAGE_LABELS):
        for path, node in source().calls.get(name, []):
            ids = [m for m in map(msgid_of, node.args) if m is not None]
            if ids:
                found["%s:%d" % (path, node.lineno)] = ids
    return found


def list_sites() -> dict[str, str]:
    """The lists the program gives the common keys and menu to (a ListGestures), by 'file:line': the class each is
    made in. The menus of these are read from the built windows, so the survey must have found each of them."""
    return {site: cls for site, cls in source().lists.items() if site.startswith("gui/")}


def popup_calls() -> list[tuple[str, ast.Call]]:
    """The popup_actions() calls of the program's windows, as (path, call)."""
    return [(path, node) for path, node in source().calls.get("popup_actions", []) if path.startswith("gui/")]
