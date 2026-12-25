# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""Force-close this game as a menu entry and as a shortcut: the last entry of the game's menu (Applications key) and an
entry of the Game menu, both closing the game as Delete in the list does (they ASK first: a popup menu opens with
nothing chosen, so Up then Enter, or the entry's letter, must not end a game by a slip; Shift+Delete is the one way
that doesn't ask), greyed without a game and while that game is being closed, with an Alt letter nobody else in those
menus has, and in the shortcuts table with no key, so that an old shortcuts file loads and is saved back whole. The
key and what is said: test_force_close_game.py."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

wx = pytest.importorskip("wx")

from alt_letters import ASSERTION, close_main_window, letter_of, main_views, open_main_window, repeated  # noqa: E402
from conftest import stand_in  # noqa: E402
from test_menu_layout import MenuFrame  # noqa: E402
from test_shortcuts_real_window import window as window  # noqa: E402, F401  # pyright: ignore[reportUnusedImport]  (a fixture)
from test_shortcuts_window import (  # noqa: E402
    GAMES, Frame, Item, app as app, press, said as said)  # pyright: ignore[reportUnusedImport]  (app, said: fixtures)
from unclefarmer import i18n, shortcuts, speech  # noqa: E402
from unclefarmer.gui import main, shortcutkeys  # noqa: E402
from unclefarmer.gui.mainparts import keys  # noqa: E402
from unclefarmer.shortcuts import EVERYWHERE, IN_APP, Shortcut  # noqa: E402

ID = "game_force_close"
LABEL = "Force-close th&is game"


@pytest.fixture
def frame() -> Iterator[Any]:
    app_ = wx.GetApp() or wx.App(False)
    i18n.load("en")
    menus = MenuFrame()
    yield menus
    menus.Destroy()
    app_.ProcessPendingEvents()


def choose(frame: Any, item: Any) -> None:
    frame.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId()))


def entries(frame: Any) -> list[Any]:
    """The action's two entries: the game's menu's (its own, the one the keys reach) and the Game menu's."""
    return [frame.action_items[ID], *[item for item, _base in frame.action_copies[ID]]]


# ================================================================ where the entry is
def test_the_game_s_menu_ends_with_the_command_and_the_game_menu_has_it_before_open_another_window(frame: Any) -> None:
    items = frame.context_menu.GetMenuItems()
    assert [item.GetItemLabel() for item in items] == ["&Tools", "&Character", "&Run", LABEL]
    assert [item.GetSubMenu() is not None for item in items] == [True, True, True, False]
    bar = frame.GetMenuBar()
    game = next(bar.GetMenu(i) for i in range(bar.GetMenuCount()) if bar.GetMenuLabelText(i) == "Game")
    labels = [item.GetItemLabel().split("\t")[0] for item in game.GetMenuItems()]
    assert labels[-2:] == [LABEL, "Open another game &window"]           # (not last: the wrap-round lands elsewhere)
    assert labels.count(LABEL) == 1


def test_one_action_two_entries_with_their_own_ids_and_the_keys_on_the_first(frame: Any) -> None:
    first, second = entries(frame)
    assert first.GetId() != second.GetId() and frame.action_ids[ID] == first.GetId()
    assert set(frame.action_handlers) == set(shortcuts.BY_ID)
    assert len({item.GetId() for item in frame.action_items.values()}) == len(frame.action_items)


@pytest.mark.parametrize("which", [0, 1])
def test_each_entry_asks_first_as_delete_in_the_list_does(frame: Any, which: int) -> None:
    """Entry 0 is the one a key given to the action reaches (its accelerator), entry 1 the Game menu's: both go
    to the window's force_close_game with the question on, so neither a slip in the popup (Up, then Enter, or the
    entry's letter) nor a key pressed by chance ends a game with no question. Only Shift+Delete in the Games list
    goes without (it calls force_close_game with no ask: test_force_close_game.py)."""
    choose(frame, entries(frame)[which])
    assert frame.calls == [("force_close_game", (), {"ask": True})]            # (the spy notes {} when it doesn't ask)


def test_up_then_enter_on_a_freshly_opened_popup_only_asks(frame: Any) -> None:
    """The risk the question is there for: the popup opens with nothing chosen, Up lands on its last entry."""
    items = frame.context_menu.GetMenuItems()
    assert items[-1].GetItemLabel() == LABEL and items[-1].GetSubMenu() is None
    choose(frame, items[-1])                                         # Up, then Enter
    assert frame.calls == [("force_close_game", (), {"ask": True})]


# ================================================================ when it can be used
def test_the_entries_follow_the_selected_game_and_are_there_for_a_game_whose_bot_runs(frame: Any) -> None:
    frame.sync_action_menus()
    assert [item.IsEnabled() for item in entries(frame)] == [True, True]
    frame.runs[1] = object()                                        # a bot is running in it: that is when it is wanted
    frame.sync_action_menus()
    assert [item.IsEnabled() for item in entries(frame)] == [True, True]
    frame.runs.clear()
    frame.game_list.SetItemState(0, 0, wx.LIST_STATE_SELECTED)       # no game selected
    frame.sync_action_menus()
    assert [item.IsEnabled() for item in entries(frame)] == [False, False]


def test_the_entries_are_greyed_while_that_game_is_being_closed_or_its_bot_still_ends(frame: Any) -> None:
    frame.killing_games = {1}
    frame.sync_action_menus()
    assert [item.IsEnabled() for item in entries(frame)] == [False, False]
    frame.killing_games = set()
    frame.runs[1] = SimpleNamespace(closed_by_force=True)           # closed: its bot has not ended yet
    frame.sync_action_menus()
    assert [item.IsEnabled() for item in entries(frame)] == [False, False]
    frame.runs[1] = SimpleNamespace(closed_by_force=False)
    frame.sync_action_menus()
    assert [item.IsEnabled() for item in entries(frame)] == [True, True]


def test_a_key_for_the_greyed_entry_says_it_cannot_be_used_now(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    told: list[str] = []
    monkeypatch.setattr(speech, "speak", stand_in(speech.speak, lambda text, interrupt=False: told.append(text) or True))
    frame.killing_games = {1}
    frame.sync_action_menus()
    choose(frame, frame.action_items[ID])                           # (the entry the accelerator reaches)
    assert frame.calls == [] and told == ["Game, Force-close this game can't be used now."]


# ================================================================ the Alt letter
def test_the_games_menu_first_level_is_looked_at_for_its_letters(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The submenus' titles and the command share Alt letters: T, C, R and the new one, I (none of the Game menu's)."""
    app_ = wx.GetApp() or wx.App(False)
    i18n.load("en")
    try:
        window = open_main_window(monkeypatch, tmp_path)
    except ASSERTION as e:
        pytest.skip("no windows here: %s" % e)
    try:
        views = dict(main_views(window))
    finally:
        close_main_window(window)
        app_.ProcessPendingEvents()
    assert views["context menu"] == ["&Tools", "&Character", "&Run", LABEL]
    assert [letter_of(label) for label in views["context menu"]] == ["t", "c", "r", "i"]
    assert LABEL in views["menu Game"] and repeated(views["menu Game"]) == {}
    assert repeated(views["context menu"]) == {}


def test_the_english_letter_is_free_in_every_language_that_has_not_translated_it_yet() -> None:
    """A language without a translation of the entry shows the English label, letter included: that letter has to be
    free in the language's Game menu and in the first level of the game's menu. No translation uses I there."""
    import os
    from unclefarmer import paths
    codes = sorted(name[:-3] for name in os.listdir(paths.LANG) if name.endswith(".po"))
    assert codes
    used: dict[str, set[str]] = {}
    try:
        for code in codes:
            i18n.load(code)
            labels = [a.label for a in shortcuts.ACTIONS if a.group == "&Game" and a.id != ID]
            used[code] = {letter_of(i18n._(label)) or "" for label in labels + ["&Tools", "&Character", "&Run"]}
    finally:
        i18n.load("en")
    assert letter_of(shortcuts.BY_ID[ID].label) == "i"
    assert [code for code, letters in used.items() if "i" in letters] == []


# ================================================================ the shortcut
def test_the_action_has_no_key_until_the_player_gives_one_and_sits_among_the_game_actions() -> None:
    action = shortcuts.BY_ID[ID]
    assert (action.keys, action.where, action.quiet, action.group) == ("", IN_APP, False, "&Game")
    assert shortcuts.label(action) == "Game, Force-close this game"
    ids = [a.id for a in shortcuts.ACTIONS]
    assert ids[ids.index("game_show") + 1: ids.index("game_open")] == [ID]
    assert shortcuts.clashes(shortcuts.defaults()) == []
    assert keys.HOTKEY_BASE + len(shortcuts.ACTIONS) < 0xBFFF          # (RegisterHotKey's ids stay in their range)


def test_an_old_shortcuts_file_without_the_action_loads_and_survives_a_save() -> None:
    old_lines = [line for line in shortcuts.render(shortcuts.defaults()).splitlines()
                 if not line.startswith(ID) and line != "# Force-close this game"]
    old = "\n".join(old_lines).replace("run_start = F5 = inapp", "run_start = F7 = inapp") + "\n"
    assert ID not in old and "run_start = F7 = inapp" in old
    table, problems = shortcuts.parse(old)
    assert problems == []                                          # no message about the action it never heard of
    assert table[ID] == Shortcut("", IN_APP) and table["run_start"] == Shortcut("F7", IN_APP)
    saved = shortcuts.render(table)
    wrote = {line for line in saved.splitlines() if " = " in line and not line.startswith("#")}
    kept = {line for line in old.splitlines() if " = " in line and not line.startswith("#")}
    assert kept <= wrote and wrote - kept == {"%s = none = inapp" % ID}      # nothing lost, the new line added
    assert shortcuts.parse(saved) == (table, [])


def test_a_player_can_give_it_a_key_in_any_spelling_but_not_a_bare_delete() -> None:
    table, problems = shortcuts.parse("game_force_close = ctrl + shift + delete = inapp\n")
    assert problems == [] and table[ID] == Shortcut("Ctrl+Shift+Delete", IN_APP)
    table, problems = shortcuts.parse("game_force_close = Delete = inapp\n")      # (it would be typed into boxes)
    assert len(problems) == 1 and table[ID] == Shortcut("", IN_APP)


def test_a_key_given_to_the_action_shows_on_both_entries_at_once(window: Any) -> None:
    """In the real window: the Keyboard shortcuts window's Save puts the keys on every entry of the action."""
    first, second = entries(window)
    assert first.GetItemLabel() == LABEL == second.GetItemLabel()           # (no key to start with)
    table = shortcuts.defaults()
    table[ID] = Shortcut("Ctrl+Shift+F9", IN_APP)
    window.apply_shortcuts(table)
    assert first.GetItemLabel() == LABEL + "\tCtrl+Shift+F9" == second.GetItemLabel()
    assert window.GetAcceleratorTable().IsOk()
    table[ID] = Shortcut("", IN_APP)
    window.apply_shortcuts(table)
    assert first.GetItemLabel() == LABEL == second.GetItemLabel()


def test_the_real_window_has_the_entries_and_the_stand_in_ones_follow_its_games(window: Any) -> None:
    assert [item.GetItemLabel() for item in window.context_menu.GetMenuItems()][-1] == LABEL
    window.sync_action_menus()
    assert [item.IsEnabled() for item in entries(window)] == [window.selected_pid() is not None] * 2


def test_a_key_from_anywhere_closes_the_game_in_front_and_waits_for_an_open_window(
        monkeypatch: pytest.MonkeyPatch, said: list[str]) -> None:
    f = Frame(GAMES, selected=0)
    f.shortcut_table[ID] = Shortcut("Ctrl+Shift+F9", EVERYWHERE)
    press(f, ID, 33, monkeypatch)
    assert f.selected == 2 and f.done == [ID] and f.raised == 1          # the game in front, Uncle Farmer forward
    f.enabled = False                                                    # a window of ours is open
    press(f, ID, 22, monkeypatch)
    assert f.selected == 2 and f.done == [ID] and said == ["Close the open Uncle Farmer window first."]


def test_a_key_for_the_entry_greyed_out_is_refused_and_said(monkeypatch: pytest.MonkeyPatch, said: list[str]) -> None:
    f = Frame(GAMES)
    f.shortcut_table[ID] = Shortcut("Ctrl+Shift+F9", EVERYWHERE)
    f.action_items[ID] = Item(False)
    press(f, ID, None, monkeypatch)
    assert f.done == [] and said == ["Game, Force-close this game can't be used now."]


def warning(keys_typed: str, where: str, action_id: str = ID) -> str:
    table = shortcuts.defaults()
    table[action_id] = Shortcut(keys_typed, where)
    dialog = SimpleNamespace(table=table, keys_of=lambda _id: keys_typed)
    return shortcutkeys.ShortcutsDialog.warning(cast(Any, dialog), action_id)


def test_the_shortcuts_window_says_what_a_key_for_this_action_does() -> None:
    assert warning("", IN_APP) == "No key: use the menu."
    for where in (IN_APP, EVERYWHERE, shortcuts.IN_GAMES):
        said_here = warning("Ctrl+Shift+F9", where)
        if where == IN_APP:               # no game is ever in front for a key that works in Uncle Farmer's windows only
            assert said_here.startswith("Ctrl+Shift+F9 closes the game selected in the list by force, after a question. ")
            assert "in front when it is one of yours" not in said_here
        else:
            assert said_here.startswith("Ctrl+Shift+F9 closes a game by force, after a question: the game in front when "
                                        "it is one of yours, otherwise the game selected in the list. ")
        assert "without asking" not in said_here             # (the key asks, as the menu entry does)
        assert said_here.endswith(warning("Ctrl+Shift+F9", where, "run_start"))      # then what any key of that kind says


def test_the_other_actions_keep_their_notes() -> None:
    assert "closes a game" not in warning("F5", IN_APP, "run_start")
    assert warning("F5", IN_APP, "run_start") == "Works while an Uncle Farmer window is in front."
    assert warning("Pause", EVERYWHERE, "run_toggle").startswith("Works everywhere")


def test_the_built_in_help_describes_the_keys_and_the_entry() -> None:
    assert "Shift+Delete        Close the selected game by force at once, without asking" in main.SHORTCUTS
    assert "Ask, then close the selected game by force" in main.SHORTCUTS
    assert "Force-close this game (it asks first)" in main.SHORTCUTS and "Force-close this game" in main.GUIDE
    assert "after a question" in main.GUIDE and "Shift+Delete in the list does it with no question" in main.GUIDE
