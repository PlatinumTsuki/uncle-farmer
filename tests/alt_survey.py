"""The Alt-letter survey: every window the player can open, in each state the window can be in, every menu and
every message box with buttons of ours, read in one language. test_alt_letters.py judges the English one and
the guards (what the survey does not see is a failure); test_alt_letters_languages.py judges each catalog.

How to make the test see something new (the failure messages say it too, REGISTER_HELP):
  - a window: a line in windows() of alt_letters.py (or, for the same window made another way, because of the
    data it is given, a line in more_windows() here);
  - a box or label that is hidden, or a label that changes while the window lives: a function in STATES that
    puts the window in each of its states and says the name of each;
  - a menu: nothing to do when it is the menu of a list with the common keys (a ListGestures: it is read from the
    list in the window built), written as a list in a popup_actions() call, or built entry by entry with
    menu.Append(wx.ID_ANY, _("...")) (an entry that is there only in some state: a conditional expression or an if
    gives one view for each way the menu can be); any other: BUILT_ELSEWHERE in alt_letters.py.

A check box or a button may go without a letter (that is no failure), but the survey also says which ones could have
one: lettering_report() lists the boxes whose own words have a letter that is free on every page they are on, and
LETTERLESS_ON_PURPOSE the ones somebody decided to leave without (uv run pytest tests/test_alt_letters.py -k could_have
-n0 -s)."""

from __future__ import annotations

import importlib
import os
import pkgutil
import re
import sys
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

import wx
from alt_letters import (
    ASSERTION, Box, close_main_window, clash_lines, ampersand_lines, entries_with_ampersand, main_views, named,
    open_main_window, popup_views, views, window_views)
from alt_rules import free_letters, letter_of
from alt_sources import field_msgids, hand_menus, lettered_msgids, list_sites, message_boxes, plain_msgids

from unclefarmer import paths

CODES = sorted(name[:-3] for name in os.listdir(paths.LANG) if name.endswith(".po"))
MAIN = "main window"
# translations of these boxes are never shown: they open before the language is loaded (the language
# question is asked of a player whose Uncle Farmer still speaks English)
ENGLISH_ONLY = ("__main__.py",)
# a window that nothing opens: written, tested, but no menu, button or key leads to it (a decision for the
# program's author: use it or delete it); it is built here so that its labels stay checked until then
NOT_REACHABLE = "live sounds (no window opens it today)"

REGISTER_HELP = """
A window, a menu, a message box or a label that changes has to be known to the Alt-letter test (tests/alt_letters.py
and tests/alt_survey.py), or its Alt letters are not looked at in any language:
  - a new window class: add a line  "name": lambda: module.Class(top, ...)  to windows() in tests/alt_letters.py;
  - the same window built another way because of what it is given (a scan, a setting): a line in more_windows()
    of tests/alt_survey.py;
  - a box that is hidden until something happens, or a label that changes while the window is open: a function in
    STATES (tests/alt_survey.py) that puts the window in each state and gives each state's name;
  - a popup menu that is not a list's own (a ListGestures) and whose entries are not a list written in the
    popup_actions() call: BUILT_ELSEWHERE in tests/alt_letters.py.
Then run:  uv run pytest tests/test_alt_letters.py tests/test_alt_letters_languages.py -n0"""

TRANSLATION_HELP = """
In a translation, give one of the two labels another letter: put the & before one of the letters the message lists
for it (those of its own words that no label of the page uses), in lang/<code>.po, then run
  uv run python -m unclefarmer --strings
and this test again. A box may have no letter; a menu entry always has one."""


def nothing(*_a: Any, **_k: Any) -> None:
    return None


def changelog_text(*_a: object, **_k: object) -> str:
    """The changelog the update window is shown (the real one is read from GitHub)."""
    return "# Changelog\n\n## 9.9.9\n\n- A test entry.\n"


def more_windows(top: Any) -> dict[str, Callable[[], Any]]:
    """The windows of windows() made another way, as the data they are given changes their labels (a skipped
    version, a scanned character, a hand-set range), and one nothing opens. Names must not repeat windows()'s."""
    from unclefarmer import settings, updater
    from unclefarmer.engine import chain as chains
    from unclefarmer.gui import bagmanager, chain, changelog, chores, common, profile, setup, sounds
    scan = {"class": "Mage", "beasts": [{"name": "Wind", "kind": "swift", "speed": 3, "level": 1},
                                        {"name": "Fang", "kind": "fierce", "speed": 0, "level": 2}],
            "hotkeys": [{"slot": 1, "key": "1", "item": "Red Potion", "count": 5, "type": 1}],
            "bag": [{"name": "Red Potion", "count": 5}, {"name": "Big Red Potion", "count": 2},
                    {"name": "Blue Potion", "count": 1}], "pets": []}
    settings.save_profile("Ann", dict(settings.PROFILE_DEFAULTS, scan=scan))        # in the test's own folder
    scanned = settings.load_profile("Ann")
    by_hand = settings.load_profile("Ann")
    by_hand["attack_range"] = 4.0
    release: updater.Release = {"version": "9.9.9", "tag": None, "notes": "A test release.", "asset": "x.zip",
                                "size": 0, "url": "", "sha256": ""}
    changed = chains.Row("Hero", "plan", "Plan 1")
    lost = chains.Row("Hero", "plan", "Gone", lost="plan:Gone")          # its plan was deleted: the chain leaves it out
    return {
        "chain row (changing a row)": lambda: chain.AddRowDialog(top, ["Hero"], ["Plan 1"], current=changed),
        "chain row (a row whose plan was deleted)": lambda: chain.AddRowDialog(top, ["Hero"], ["Plan 1"], current=lost),
        "key (may be left empty)": lambda: common.KeyDialog(top, "Attack", "1", optional=True),
        "update": lambda: changelog.ChangelogDialog(top, release),
        "settings (a skipped version)": lambda: setup.SetupDialog(top, {"skip_version": "9.9.9"}),
        "construction scan (cannot act)": lambda: chores.ConstructionScanDialog(top, False),
        "character (scanned)": lambda: profile.ProfileDialog(top, "Ann"),
        "advanced (scanned class)": lambda: profile.AdvancedDialog(top, "Ann", scanned),
        "advanced (attack range by hand)": lambda: profile.AdvancedDialog(top, "Ann", by_hand),
        "bag manager (scanned)": lambda: bagmanager.BagManagerDialog(top, "Ann"),
        NOT_REACHABLE: lambda: sounds.LiveSoundsPanel(top, 42, nothing, start_worker=False),
    }


# ------------------------------------------------------------------------ the states of a window
# name of a window (as in windows() or more_windows()) -> a function that puts the window in each of its states and
# gives the name of each, one at a time: the survey takes the window's views after each.

def market_states(window: Any) -> Iterator[str]:
    """Each kind of search: the boxes it does not use are hidden (Seller IDs, Pages)."""
    from unclefarmer.gui import market
    for i, kind in enumerate(market.KINDS):
        window.kind.SetSelection(i)
        window.sync_kind()
        yield "search " + kind


CHAT_LINE = {"when": 0.0, "channel": "4", "name": "Bob", "peer": "Bob", "mine": False,
             "text": "R&C and Tom & Jerry"}                  # an & in the game's text: it must not become a letter


def chat_states(window: Any) -> Iterator[str]:
    """Replying (a bar with Cancel reply that is hidden otherwise, on each tab) and recording a voice message."""
    for private, tab in ((False, "Channels"), (True, "Private chats")):
        window.begin_reply(private, dict(CHAT_LINE))
        yield "replying on %s" % tab
        window.cancel_reply(private)
    window.set_recording(True)
    yield "recording"
    window.set_recording(False)


def answers(value: bool) -> Callable[[object], bool]:
    return lambda _pid: value


def waits(value: bool) -> Callable[[object], object]:
    return lambda _pid: object() if value else None


def pause_states(frame: Any) -> Iterator[str]:
    """The Pause button's three labels: Pause, Go on (a paused run), Log back in now (a wait with the character out)."""
    for state, paused, waiting in (("running", False, False), ("paused", True, False), ("waiting", False, True)):
        frame.is_paused = answers(paused)
        frame.waiting_bot = waits(waiting)
        frame.sync_pause()
        yield state
    del frame.is_paused, frame.waiting_bot
    frame.sync_pause()


STATES: dict[str, Callable[[Any], Iterator[str]]] = {"market": market_states, "chat": chat_states}


def no_states(_window: Any) -> Iterator[str]:
    return iter(())


# the views of a list's menu (alt_letters.list_menu_views), and all the views that are menus: the menu bar's,
# the game's, a list's (the others are what a window shows at once)
LIST_MENU = "list menu "
MENU_VIEWS = ("menu ", "context menu", LIST_MENU)


# ------------------------------------------------------------------------ the survey
@dataclass
class Survey:
    """Everything read from the windows in one language."""
    code: str
    views: list[tuple[str, list[str]]] = field(default_factory=lambda: [])      # (where, labels), all that is shown
    menus: set[str] = field(default_factory=lambda: set[str]())                 # the names of the views that are menus
    entries: list[str] = field(default_factory=lambda: [])                      # list entries that look like labels
    hidden: dict[str, set[str]] = field(default_factory=lambda: {})             # window class -> lettered labels hidden when it opens
    shown: dict[str, set[str]] = field(default_factory=lambda: {})              # window class -> every label it shows
    classes: set[type] = field(default_factory=lambda: set[type]())             # every class of a built window or control
    names: set[str] = field(default_factory=lambda: set[str]())                 # the windows built
    # the names of the classes of the built windows that have a list with the common keys (a ListGestures), whose
    # menu is read from the window
    list_classes: set[str] = field(default_factory=lambda: set[str]())
    # for the report of the boxes that could have a letter, read while the language is loaded: the texts that are
    # built from a name (a pattern each) and the labels left without a letter on purpose, in this language
    fielded: list[re.Pattern[str]] = field(default_factory=lambda: list[re.Pattern[str]]())
    on_purpose: set[str] = field(default_factory=lambda: set[str]())
    # in a language: the texts whose English text has no letter (a translation never adds an &, so a box of these has
    # nothing to take in this language alone)
    english_plain: set[str] = field(default_factory=lambda: set[str]())

    # -- what the windows hold
    def note(self, name: str, window: Any) -> list[tuple[str, list[str]]]:
        """Called with each window built, before it is destroyed: what it hides and holds, and its other states."""
        cls = type(window).__name__
        self.names.add(name)
        self.classes |= classes_of(window)
        hidden: list[str] = []
        first = list(views(window, "", hidden))
        self.hidden.setdefault(cls, set()).update(label for label in hidden if letter_of(label))
        self.shown.setdefault(cls, set()).update(label for _where, labels in first for label in labels)
        self.entries += ["%s: %r" % (name, entry) for entry in entries_with_ampersand(window)]
        self.note_lists(window)
        more: list[tuple[str, list[str]]] = []
        windows_before = len(wx.GetTopLevelWindows())
        for state in STATES.get(name, no_states)(window):
            for where, labels in views(window):
                more.append((named("%s [%s]" % (name, state), where), labels))
                self.shown[cls].update(labels)
        if len(wx.GetTopLevelWindows()) != windows_before:           # a state must only change the window it is given
            raise AssertionError("the states of %r opened a window and left it open" % name)
        return more

    def note_lists(self, window: Any) -> None:
        """The classes of a window that has lists with the common keys. The menu of each list is read from the
        window itself (alt_letters.list_menu_views, which window_views and main_views add to the views): this
        notes which classes it was read in, for lists_never_built."""
        from unclefarmer.gui import listgestures
        if listgestures.lists_in(window):
            self.list_classes |= {klass.__name__ for klass in classes_of(window)}
            for value in cast("dict[str, Any]", vars(window)).values():          # (a helper class the window keeps)
                self.list_classes |= {klass.__name__ for klass in type(value).__mro__}

    def menu(self, where: str, labels: list[str]) -> None:
        self.views.append((where, labels))
        self.menus.add(where)

    # -- the menus and boxes read from the source
    def add_menus_and_boxes(self) -> None:
        from unclefarmer.i18n import _
        for where, labels in popup_views():
            self.menu(where, labels)
        for where, ids in hand_menus().items():
            self.menu("hand menu " + where, [_(msgid) for msgid in ids])
        for where, ids in message_boxes().items():
            if self.code == "en" or not where.startswith(ENGLISH_ONLY):
                self.views.append(("message box " + where, [_(msgid) for msgid in ids]))

    def main(self, frame: Any) -> None:
        """The main window: each tab with the menu bar, each menu, the Pause button in each of its labels."""
        cls = type(frame).__name__
        hidden: list[str] = []
        list(views(frame, MAIN, hidden))
        self.hidden.setdefault(cls, set()).update(label for label in hidden if letter_of(label))
        self.classes |= classes_of(frame)
        self.names.add(MAIN)
        self.note_lists(frame)
        shown = self.shown.setdefault(cls, set())
        self.add_main(main_views(frame), "", shown)          # (with the game's menu: its titles and its submenus)
        for state in pause_states(frame):
            self.add_main(main_views(frame), " [pause button: %s]" % state, shown)

    def add_main(self, found: list[tuple[str, list[str]]], state: str, shown: set[str]) -> None:
        """The main window's views (the menus only once: the Pause button does not change them)."""
        for where, labels in found:
            is_menu = where.startswith(MENU_VIEWS)
            if is_menu and state:
                continue
            name = where.replace(MAIN, MAIN + state, 1) if where.startswith(MAIN) else where
            if is_menu:
                self.menu(name, labels)
            else:
                self.views.append((name, labels))
            shown.update(labels)


def classes_of(window: Any) -> set[type]:
    """The classes of a window and of everything under it, with their bases."""
    found: set[type] = set(type(window).__mro__)
    for child in window.GetChildren():
        found |= classes_of(child)
    return found


_SURVEYS: dict[str, Survey] = {}


def survey(code: str, folder: Any, monkeypatch: Any) -> Survey:
    """The survey in a language ('en' or a catalog code): built once per process, as it takes a while."""
    if code in _SURVEYS:
        return _SURVEYS[code]
    from unclefarmer import i18n, updater
    app = wx.GetApp() or wx.App(False)
    i18n.load(code)
    try:
        found = Survey(code)
        monkeypatch.setattr(updater, "read_changelog", changelog_text)           # no request to GitHub
        frame = open_main_window(monkeypatch, folder)
        try:
            found.main(frame)
        finally:
            close_main_window(frame)
        top = wx.Frame(None)
        try:
            found.views += window_views(top, extra=more_windows(top), inspect=found.note)
            found.menus |= {where for where, _labels in found.views if where.startswith(LIST_MENU)}
            found.add_menus_and_boxes()
            found.fielded, found.on_purpose = fielded_patterns(), {i18n._(msgid) for msgid in LETTERLESS_ON_PURPOSE}
            found.english_plain = english_plain_texts(code)
        finally:
            top.Destroy()
            app.ProcessPendingEvents()
    finally:
        i18n.load("en")
    _SURVEYS[code] = found
    return found


def built_survey(code: str, folder: Any, monkeypatch: Any) -> Survey:
    """survey(), or a skipped test where no window can be made."""
    import pytest
    try:
        return survey(code, folder, monkeypatch)
    except ASSERTION as e:
        pytest.skip("no windows here: %s" % e)


# ------------------------------------------------------------------------ what a survey says is wrong
def letterless_menu_lines(found: Survey) -> list[str]:
    """Every entry of a menu has an Alt letter (a menu has room for one each: it is how a keyboard player
    reaches an entry without the arrow keys)."""
    return ["%s: %r has no Alt letter" % (where, label) for where, labels in found.views if where in found.menus
            for label in labels if letter_of(label) is None]


def problems(found: Survey) -> dict[str, list[str]]:
    """What is wrong with the Alt letters in this language, by kind (only the kinds that have something)."""
    out = {"a letter used twice on what is shown at once": clash_lines(found.views),
           "an & that is not a letter": ampersand_lines(found.views),
           "a menu entry with no letter": letterless_menu_lines(found),
           "a list entry that looks like a label (its & is shown as it is)": found.entries}
    return {kind: lines for kind, lines in out.items() if lines}


def report(found: dict[str, list[str]], how: str = REGISTER_HELP) -> str:
    """The failure message: each kind of problem with its lines, then how to put it right (how)."""
    return "\n".join("%s:\n  %s" % (kind, "\n  ".join(lines)) for kind, lines in found.items()) + "\n" + how


# ------------------------------------------------------------------------ the boxes that could have a letter (a report)
# Check boxes and buttons left without an Alt letter on purpose, by their English label: why. The report counts them
# instead of listing them each time. A label goes here once somebody has decided that it has none.
LETTERLESS_ON_PURPOSE: dict[str, str] = {
    "Close": "an ordinary Close button goes without a letter, like the standard Close buttons",
}

# What a line of the report says when the box could take a letter in this language but its English text has none: the
# catalogs keep the & of a text (a translation may drop its only letter, never add one), so there is nothing to do.
NOTHING_TO_DO = " (its English text has no letter: nothing to do)"


def fielded_patterns() -> list[re.Pattern[str]]:
    """A pattern for every text of the program that is built from a name ({card} ({n} in the bag)), in the language
    now loaded: a label that matches one has the game's or a player's words in it, and no & may go into those."""
    from unclefarmer.i18n import _
    patterns: list[re.Pattern[str]] = []
    for msgid in field_msgids():
        body = "".join(".*" if part.startswith("{") else re.escape(part) for part in re.split(r"(\{[^{}]*\})", _(msgid)))
        patterns.append(re.compile(body + r"(\.\.\.|…)?", re.S))
    return patterns


def english_plain_texts(code: str) -> set[str]:
    """In the language now loaded, the texts whose English text has no Alt letter (none in English itself, where a
    box without a letter can be given one). A text that is also what a lettered text was translated to without its
    letter ("Enregistrer" for "Sa&ve") is not one of them: its English text has a letter."""
    from unclefarmer.i18n import _
    if code == "en":
        return set()
    dropped = {_(msgid) for msgid, _where in lettered_msgids()}
    return {_(msgid) for msgid in plain_msgids()} - {text for text in dropped if letter_of(text) is None}


def lettering_report(found: list[tuple[str, list[str]]], known: Collection[str] = (),
                     fielded: Sequence[re.Pattern[str]] = (), accents: bool = False,
                     english_plain: Collection[str] = ()) -> list[str]:
    """The check boxes and buttons (the labels that alt_letters.labels_of gives as a Box) that have no Alt letter
    although a letter of their own words is free on every page they are on, one line each, with those letters.

    This is a report and never a failure: a box may go without a letter, and a page full of controls must never
    stop somebody from adding one. A label is left out when
      - it is one of `known` (left without a letter on purpose),
      - it is built from a name of the game or of a player (it matches one of `fielded`: no & may go into those),
      - it is on one page twice (it needs two different texts before it can have a letter: the line says so),
      - or the letters it could take are all needed by other boxes of its pages (the letters are handed out one
        box at a time, the box with the fewest free letters first, so every box listed can have its own at once).
    The letters suggested are the unaccented ones unless `accents` (the Turkish keyboard has ç ğ ö ş ü keys).
    A label of `english_plain` (in a language: the texts whose English text has no letter) could take one in this
    language alone, which the catalogs do not allow (a translation never adds an &): its line says there is nothing
    to do, and it takes no letter from the boxes that can have one."""
    places: dict[str, list[int]] = {}
    for v, (_where, labels) in enumerate(found):
        for label in labels:
            if (isinstance(label, Box) and letter_of(label) is None and label not in known
                    and not any(pattern.fullmatch(label) for pattern in fielded)):
                places.setdefault(str(label), []).append(v)
    lines: list[str] = []
    domains: dict[str, list[str]] = {}
    for label, at in places.items():
        twice = sorted({named_window(found[v][0]) for v in at
                        if sum(1 for x in found[v][1] if isinstance(x, Box) and x == label) > 1})
        if twice:
            lines.append("%r is written twice on a page of %s: it needs two different texts before it can have a letter"
                         % (label, ", ".join(twice)))
            continue
        used = {letter for v in at for letter in map(letter_of, found[v][1]) if letter is not None}
        free = [x for x in free_letters(label, used, len(label)) if x.isalpha() and (accents or x.isascii())]
        if free:
            domains[label] = free
    nothing = {label for label in domains                       # (a button that opens a window has "..." after its text)
               if label in english_plain or label.removesuffix("...").removesuffix("…") in english_plain}
    taken: dict[str, str] = {}              # label -> the letter kept for it while the other boxes are handed theirs
    doable = {label: free for label, free in domains.items() if label not in nothing}
    for label in sorted(doable, key=lambda x: (len(doable[x]), x)):
        busy = {letter for other, letter in taken.items() if set(places[other]) & set(places[label])}
        letter = next((x for x in doable[label] if x not in busy), None)
        if letter is not None:
            taken[label] = letter
    for label in sorted([*taken, *nothing]):
        windows = list(dict.fromkeys(named_window(found[v][0]) for v in places[label]))
        lines.append("%r (%s) could take %s%s" % (label, ", ".join(windows[:3]) + (", ..." if len(windows) > 3 else ""),
                                                  ", ".join(domains[label][:6]), NOTHING_TO_DO if label in nothing else ""))
    return sorted(lines)


def named_window(where: str) -> str:
    """The window of a view's name: 'character / Team' -> 'character', 'chat [recording]' -> 'chat'."""
    return where.split(" / ")[0].split(" [")[0]


def lettering_text(found: Survey) -> str:
    """What a survey says about the check boxes and buttons that could have a letter, ready to print."""
    every = lettering_report(found.views, found.on_purpose, found.fielded, accents=found.code == "tr",
                             english_plain=found.english_plain)
    lines = [line for line in every if not line.endswith(NOTHING_TO_DO)]         # (what somebody can do something about)
    nothing = [line for line in every if line.endswith(NOTHING_TO_DO)]
    left = sorted({str(label) for _where, labels in found.views for label in labels
                   if isinstance(label, Box) and letter_of(label) is None and label in found.on_purpose})
    head = ("Alt letters, %s: check boxes and buttons without a letter that could have one (a letter of their own "
            "words is free): %d" % (found.code, len(lines))) if lines else (
        "Alt letters, %s: every check box and button that could have a letter has one" % found.code)
    tail = ("%d more are left without one on purpose (LETTERLESS_ON_PURPOSE in tests/alt_survey.py)" % len(left)
            if left else "")
    note = ("A letter free here may be taken in a language that shows the English text: run the language tests too."
            if found.code == "en" and lines else "")
    return "\n".join(part for part in (head, *("  " + line for line in [*lines, *nothing]), tail, note) if part)


# ------------------------------------------------------------------------ what the survey did not see (English)
def label_is_shown(msgid: str, shown: set[str]) -> bool:
    """Whether a label of the program ({fields} filled in by anything, a trailing ... for a dialog it opens) is among
    the labels shown."""
    if "{" not in msgid:
        return msgid in shown or msgid + "..." in shown or msgid + "…" in shown
    body = "".join(".*" if part.startswith("{") else re.escape(part) for part in re.split(r"(\{[^{}]*\})", msgid))
    pattern = re.compile(body + r"(\.\.\.|…)?", re.S)
    return any(pattern.fullmatch(label) for label in shown)


def every_label(found: Survey) -> set[str]:
    return {label for _where, labels in found.views for label in labels}


def unseen_labels(found: Survey) -> list[str]:
    """The labels with a letter that a _() or N_() of the program gives and that no view shows."""
    shown = every_label(found)
    return sorted({"%s (%s)" % (msgid, at) for msgid, at in lettered_msgids() if not label_is_shown(msgid, shown)})


def hidden_never_shown(found: Survey) -> list[str]:
    """The labels with a letter a window hides when it opens and shows in none of the states the survey tried."""
    return sorted("%s hides %r in every state tried" % (cls, label)
                  for cls, hidden in found.hidden.items() for label in sorted(hidden - found.shown.get(cls, set())))


def gui_window_classes() -> list[type]:
    """Every class of the program's windows (wx.Window or a subclass), the bases and mixins included."""
    import unclefarmer.gui as gui
    for info in pkgutil.walk_packages(gui.__path__, "unclefarmer.gui."):
        importlib.import_module(info.name)
    return [cls for name, module in sorted(sys.modules.items()) if name.startswith("unclefarmer.gui") and module
            for cls in vars(module).values()
            if isinstance(cls, type) and issubclass(cls, wx.Window) and cls.__module__ == name]


def classes_never_built(found: Survey) -> list[str]:
    """The window classes the survey built nothing of (neither the class itself, nor a window or control under
    one, nor a class that inherits from it): their labels are not read."""
    return sorted("%s.%s" % (cls.__module__, cls.__qualname__) for cls in gui_window_classes() if cls not in found.classes)


def lists_never_built(found: Survey) -> list[str]:
    """The menu of a list with the common keys (a ListGestures) is read from the list in the window built: each place
    the program makes one must be in a class of a window the survey built that has lists, or its menu is not read."""
    return ["%s: the ListGestures made in %s is in no window the survey built, so its menu is not read (add the "
            "window to windows() in tests/alt_letters.py)" % (site, cls or "no class")
            for site, cls in sorted(list_sites().items()) if cls not in found.list_classes]


def registry_problems(found: Survey) -> list[str]:
    """STATES must name windows that exist."""
    return ["STATES has %r, no window of that name is built" % name for name in sorted(STATES) if name not in found.names]


def guards(found: Survey) -> dict[str, list[str]]:
    """What the English survey did not see, by kind (only the kinds that have something)."""
    out = {"a label with a letter that no window or menu shows": unseen_labels(found),
           "a box or label hidden in every state tried": hidden_never_shown(found),
           "a window class that no window built has": classes_never_built(found),
           "a list whose menu was not read": lists_never_built(found),
           "a state registered for a window that does not exist": registry_problems(found),
           "something the survey should have reached": reached(found)}
    return {kind: lines for kind, lines in out.items() if lines}


def reached(found: Survey) -> list[str]:
    """What a survey that looked at everything must have reached: a view of each state of the windows that have
    states and of the main window's Pause button, the hand-built menus and the message boxes. A survey that
    reached less says it looked at less than it did."""
    lines: list[str] = []
    if len(found.views) < 150:
        lines.append("only %d views were read" % len(found.views))
    for name in STATES:
        if not any(where.startswith("%s [" % name) for where, _labels in found.views):
            lines.append("window %r: no view of any of its states" % name)
    for state in ("running", "paused", "waiting"):
        if not any(where.startswith("%s [pause button: %s]" % (MAIN, state)) for where, _labels in found.views):
            lines.append("the main window with its Pause button %s was not read" % state)
    lists = sum(1 for where, _labels in found.views if where.startswith(LIST_MENU))
    if lists < 20:
        lines.append("only %d menus of lists with the common keys were read" % lists)
    for what, count, least in (("hand-built menu", len(hand_menus()), 1), ("message box", len(message_boxes()), 2)):
        if count < least:
            lines.append("only %d %s read from the source" % (count, what))
    return lines
