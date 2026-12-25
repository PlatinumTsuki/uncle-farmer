"""The common keys and menu of the lists you edit (unclefarmer/gui/listgestures.py), on real list
controls in a real dialog: Enter, Delete, F2, Ctrl+N, Alt+Up and Down, Ctrl+Space and the menu. What the
windows do with them is in test_list_gestures_windows.py."""

from __future__ import annotations

import gc
import os
from collections.abc import Iterator
from typing import Any

import pytest

from gesture_tools import FakeNvda, choose_in_menu, focus_on, held, key_event, listen, menu_of, press, texts, where_focus_goes

wx = pytest.importorskip("wx")

from unclefarmer import i18n, paths, shortcuts, speech  # noqa: E402
from unclefarmer.gui import listgestures  # noqa: E402
from unclefarmer.gui.listgestures import Act, ListGestures  # noqa: E402

CODES = sorted(name[:-3] for name in os.listdir(paths.LANG) if name.endswith(".po"))


@pytest.fixture
def dialog() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    try:
        window = wx.Dialog(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    default = wx.Button(window, wx.ID_OK, "Save")
    default.SetDefault()
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


class Demo:
    """A list of named entries with every action a list can have, on a list box or a report list."""

    def __init__(self, window: Any, kind: str, names: list[str], **options: Any) -> None:
        self.window = window
        self.names = list(names)
        self.on = {n: True for n in names}
        self.log: list[str] = []
        self.refuse: str | None = None          # an action that does nothing and says so by returning False
        if kind == "box":
            self.control: Any = wx.ListBox(window)
        else:
            self.control = wx.ListCtrl(window, style=wx.LC_REPORT | wx.LC_SINGLE_SEL)
            self.control.InsertColumn(0, "Name")
            self.control.InsertColumn(1, "On")
        self.fill()
        self.gestures = ListGestures(self.control, self.acts(), size=lambda: len(self.names), **options)

    def acts(self) -> list[Act]:
        return [
            Act("add", "&Add", self.add, opens=True),
            Act("edit", "&Edit", lambda: self.note("edit"), opens=True),
            Act("rename", "Re&name", lambda: self.note("rename"), opens=True),
            Act("toggle", "Enable/&disable", self.toggle, state=lambda i: self.on[self.names[i]]),
            Act("up", "Move &up", lambda: self.move(-1)),
            Act("down", "Move do&wn", lambda: self.move(1)),
            Act("remove", "&Remove", self.remove),
        ]

    def fill(self, select: int | None = None) -> None:
        shown = [n + (", on" if self.on[n] else ", off") for n in self.names]
        if isinstance(self.control, wx.ListCtrl):
            self.control.DeleteAllItems()
            for i, n in enumerate(self.names):
                self.control.InsertItem(i, n)
                self.control.SetItem(i, 1, "on" if self.on[n] else "off")
            if select is not None and self.names:
                listgestures.select_row(self.control, select)
        else:
            self.control.Set(shown)
            if select is not None and self.names:
                self.control.SetSelection(select)

    def chosen(self) -> int:
        return self.gestures.rows.selected()

    def note(self, what: str) -> object:
        self.log.append("%s %d" % (what, self.chosen()))
        return False if self.refuse == what else None

    def add(self) -> None:
        self.names.append("new%d" % len(self.names))
        self.on[self.names[-1]] = True
        self.fill(len(self.names) - 1)
        self.log.append("add")

    def toggle(self) -> None:
        name = self.names[self.chosen()]
        self.on[name] = not self.on[name]
        self.fill(self.chosen())

    def move(self, step: int) -> None:
        i = self.chosen()
        self.names[i], self.names[i + step] = self.names[i + step], self.names[i]
        self.fill(i + step)

    def remove(self) -> object:
        if self.refuse == "remove":
            return False
        del self.names[self.chosen()]
        self.fill(0 if self.names else None)         # a window that forgets the place: the module keeps it


KINDS = ["box", "report"]


@pytest.fixture(params=KINDS)
def demo(request: Any, dialog: Any) -> Demo:
    return Demo(dialog, request.param, ["Wolf", "Boar", "Fox"])


def say_of(nvda: FakeNvda) -> list[str]:
    return nvda.said


# ------------------------------------------------------------------------------ the table of keys
def test_no_two_actions_share_a_key() -> None:
    seen: dict[tuple[int, bool, bool, bool], str] = {}
    for kind, keys in listgestures.KEYS.items():
        for key in keys:
            ident = (key.code, key.ctrl, key.alt, key.shift)
            assert ident not in seen, (kind, seen.get(ident))
            seen[ident] = kind


def test_no_list_key_is_a_shortcut_that_works_in_the_games_or_everywhere() -> None:
    taken = {s.keys for s in shortcuts.defaults().values() if s.where != shortcuts.IN_APP}
    for keys in listgestures.KEYS.values():
        for key in keys:
            assert key.text not in taken
    assert not {k.text for ks in listgestures.KEYS.values() for k in ks} & shortcuts.RESERVED


def test_the_keys_written_in_menus_are_the_keys_of_the_table() -> None:
    assert {kind: keys[0].text for kind, keys in listgestures.KEYS.items()} == {
        "add": "Ctrl+N", "edit": "Enter", "rename": "F2", "toggle": "Ctrl+Space", "up": "Alt+Up",
        "down": "Alt+Down", "left": "Alt+Left", "right": "Alt+Right", "remove": "Delete"}


def test_the_spoken_name_of_an_action_has_no_alt_letter_in_any_way_a_language_writes_it() -> None:
    from unclefarmer.gui.listgestures import spoken
    assert spoken("&Add") == "Add"
    assert spoken("Re&name...") == "Rename"
    assert spoken("Ekle (&A)") == "Ekle"                        # Turkish
    assert spoken("Aşağı taşı (&W)") == "Aşağı taşı"
    assert spoken("Eliminar (&D)") == "Eliminar"                # Spanish
    assert spoken("Añadir (&A)...") == "Añadir"
    assert spoken("Tom && &Jerry") == "Tom & Jerry"
    assert spoken("Move to Mute List") == "Move to Mute List"
    assert spoken("&Open\u2026") == "Open"


def test_the_shortcuts_label_drops_the_alt_letter_in_every_language_too() -> None:
    from unclefarmer.i18n import without_mark
    assert without_mark("Sil (&D)") == "Sil"
    assert without_mark("&Sil") == "Sil"
    assert without_mark("100%% && more") == "100%% & more"


def test_a_label_with_its_mark_before_a_colon_is_read_without_the_mark() -> None:
    """The real Spanish, Turkish and French labels of the Silencer's lists ("(&M):" keeps its letter if only a
    mark at the very end is looked for)."""
    from unclefarmer.i18n import label_name, without_mark
    assert without_mark("Sonidos silenciados (&M):") == "Sonidos silenciados:"
    assert without_mark("Susturulan sesler (&M):") == "Susturulan sesler:"
    assert without_mark("Sesler (&M) :") == "Sesler :"
    assert without_mark("Ekle (&A)...") == "Ekle..." and without_mark("Ekle (&A)") == "Ekle"
    assert without_mark("Save (&S) as (&T)") == "Save (S) as"               # only a mark at the end is one of those
    assert label_name("Sonidos silenciados (&M):") == "Sonidos silenciados"
    assert label_name("Susturulan sesler (&M):") == "Susturulan sesler"
    assert label_name("Sons &muets :") == "Sons muets"                      # French: a space before the colon
    assert label_name("Sons &muets\u00a0:") == "Sons muets"                 # (a no-break one too)
    assert label_name("&Muted Sounds:") == "Muted Sounds" and label_name("S&ounds:") == "Sounds"
    assert label_name("Move to &Keep") == "Move to Keep" and label_name("") == ""


# ------------------------------------------------------------------------------ the keys, one by one
def test_delete_removes_says_it_and_keeps_the_place(demo: Demo, dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    demo.control.SetFocus()
    demo.fill(1)
    event = press(monkeypatch, dialog, demo.control, wx.WXK_DELETE)
    assert demo.names == ["Wolf", "Fox"] and not event.GetSkipped()
    assert demo.chosen() == 1                                    # the next entry is the chosen one
    assert nvda.said == ["Removed: Boar, on."]


def test_the_last_entry_removed_says_the_list_is_empty_and_the_next_key_says_it_cannot(
        dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    d = Demo(dialog, "box", ["Only"])
    d.fill(0)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert d.names == [] and nvda.said == ["Removed: Only, on. The list is empty."]
    nvda.said.clear()
    event = press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert nvda.said == ["Remove can't be used now."] and not event.GetSkipped()


def test_enter_edits_and_the_keypad_enter_and_delete_are_the_same_keys(demo: Demo, dialog: Any,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    demo.fill(2)
    press(monkeypatch, dialog, demo.control, wx.WXK_RETURN)
    press(monkeypatch, dialog, demo.control, wx.WXK_NUMPAD_ENTER)
    assert demo.log == ["edit 2", "edit 2"]
    press(monkeypatch, dialog, demo.control, wx.WXK_NUMPAD_DELETE)
    assert demo.names == ["Wolf", "Boar"]


@pytest.mark.parametrize("code,kwargs", [(wx.WXK_DELETE, {"shift": True}), (wx.WXK_DELETE, {"ctrl": True}),
                                         (wx.WXK_DELETE, {"alt": True}), (wx.WXK_RETURN, {"shift": True}),
                                         (wx.WXK_RETURN, {"ctrl": True})])
def test_enter_and_delete_have_always_worked_with_a_modifier_held_and_still_do(
        demo: Demo, dialog: Any, monkeypatch: pytest.MonkeyPatch, code: int, kwargs: dict[str, bool]) -> None:
    listen(monkeypatch)
    demo.fill(0)
    event = press(monkeypatch, dialog, demo.control, code, **kwargs)
    assert not event.GetSkipped()
    assert demo.log == ["edit 0"] if code == wx.WXK_RETURN else demo.names == ["Boar", "Fox"]


def test_a_strict_list_leaves_enter_and_delete_with_a_modifier_to_the_control(
        dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    d = Demo(dialog, "box", ["Wolf", "Boar"], strict=True)
    d.fill(0)
    for code in (wx.WXK_RETURN, wx.WXK_DELETE):
        for mods in ({"shift": True}, {"ctrl": True}, {"alt": True}):
            assert press(monkeypatch, dialog, d.control, code, **mods).GetSkipped()
    assert d.names == ["Wolf", "Boar"] and d.log == []
    assert not press(monkeypatch, dialog, d.control, wx.WXK_DELETE).GetSkipped() and d.names == ["Boar"]


@pytest.mark.parametrize("code,kwargs", [(wx.WXK_F2, {"shift": True}), (wx.WXK_F2, {"ctrl": True}),
                                         (ord("N"), {}), (ord("N"), {"ctrl": True, "shift": True}),
                                         (ord("N"), {"ctrl": True, "alt": True}),      # AltGr
                                         (wx.WXK_SPACE, {}), (wx.WXK_SPACE, {"shift": True}),
                                         (wx.WXK_UP, {}), (wx.WXK_UP, {"alt": True, "shift": True}),
                                         (wx.WXK_DOWN, {"ctrl": True}), (wx.WXK_F5, {})])
def test_other_keys_and_other_modifiers_are_left_to_the_control(
        demo: Demo, dialog: Any, monkeypatch: pytest.MonkeyPatch, code: int, kwargs: dict[str, bool]) -> None:
    nvda = listen(monkeypatch)
    demo.fill(1)
    event = press(monkeypatch, dialog, demo.control, code, **kwargs)
    assert event.GetSkipped() and demo.log == [] and demo.names == ["Wolf", "Boar", "Fox"] and nvda.said == []


def test_f2_renames_and_ctrl_n_adds(demo: Demo, dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    demo.fill(1)
    press(monkeypatch, dialog, demo.control, wx.WXK_F2)
    press(monkeypatch, dialog, demo.control, ord("N"), ctrl=True)
    assert demo.log == ["rename 1", "add"] and demo.names[-1] == "new3"


def test_alt_up_and_down_move_the_entry_and_say_where_it_is(demo: Demo, dialog: Any,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    demo.fill(1)
    press(monkeypatch, dialog, demo.control, wx.WXK_DOWN, alt=True)
    assert demo.names == ["Wolf", "Fox", "Boar"] and demo.chosen() == 2
    assert nvda.said == ["Moved to place 3 of 3: Boar, on."]
    press(monkeypatch, dialog, demo.control, wx.WXK_UP, alt=True)
    press(monkeypatch, dialog, demo.control, wx.WXK_UP, alt=True)
    assert demo.names == ["Boar", "Wolf", "Fox"] and nvda.said[-1] == "Moved to place 1 of 3: Boar, on."


def test_move_stops_at_the_ends_and_says_so(demo: Demo, dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    demo.fill(0)
    event = press(monkeypatch, dialog, demo.control, wx.WXK_UP, alt=True)
    assert nvda.said == ["Move up can't be used now."] and not event.GetSkipped()
    demo.fill(2)
    press(monkeypatch, dialog, demo.control, wx.WXK_DOWN, alt=True)
    assert nvda.said[-1] == "Move down can't be used now." and demo.names == ["Wolf", "Boar", "Fox"]


def test_ctrl_space_turns_an_entry_on_or_off_and_says_the_new_state_and_space_is_left_alone(
        demo: Demo, dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    demo.fill(1)
    press(monkeypatch, dialog, demo.control, wx.WXK_SPACE, ctrl=True)
    assert demo.on["Boar"] is False and nvda.said == ["Turned off: Boar, off."]
    press(monkeypatch, dialog, demo.control, wx.WXK_SPACE, ctrl=True)
    assert demo.on["Boar"] is True and nvda.said[-1] == "Turned on: Boar, on."
    assert press(monkeypatch, dialog, demo.control, wx.WXK_SPACE).GetSkipped()      # a typed space is the list's


def test_an_empty_list_says_what_cannot_be_used_and_keeps_the_key(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    for kind in KINDS:
        d = Demo(dialog, kind, [])
        nvda.said.clear()
        for code, mods, name in ((wx.WXK_DELETE, {}, "Remove"), (wx.WXK_F2, {}, "Rename"),
                                 (wx.WXK_UP, {"alt": True}, "Move up"), (wx.WXK_DOWN, {"alt": True}, "Move down"),
                                 (wx.WXK_SPACE, {"ctrl": True}, "Enable/disable")):
            event = press(monkeypatch, dialog, d.control, code, **mods)
            assert not event.GetSkipped()
            assert nvda.said[-1] == "%s can't be used now." % name
        assert d.log == [] and d.names == []
        press(monkeypatch, dialog, d.control, ord("N"), ctrl=True)               # adding needs no row
        assert d.names == ["new0"]


def test_enter_with_nothing_to_edit_goes_to_the_window_unless_the_list_holds_it(
        dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    free = Demo(dialog, "box", [])
    assert press(monkeypatch, dialog, free.control, wx.WXK_RETURN).GetSkipped() and nvda.said == []
    keeper = Demo(dialog, "box", [], hold_enter=True)
    assert not press(monkeypatch, dialog, keeper.control, wx.WXK_RETURN).GetSkipped()
    assert nvda.said == ["Edit can't be used now."]


def test_nothing_chosen_greys_the_row_actions_and_a_choice_past_the_data_is_nothing_chosen(
        dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    d = Demo(dialog, "box", ["Wolf", "Boar"])
    d.control.SetSelection(wx.NOT_FOUND)
    menus = menu_of(monkeypatch)
    d.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
    enabled = {label.split("\t")[0]: on for label, _handler, on in menus[0]}
    assert enabled == {"&Add...": True, "&Edit...": False, "Re&name...": False, "Enable/&disable": False,
                       "Move &up": False, "Move do&wn": False, "&Remove": False}
    d.control.SetSelection(1)
    d.names.pop()                                   # the data is shorter than the control for a moment
    assert d.gestures.chosen() == -1 and not d.gestures.available(d.gestures.acts[-1])


def test_equal_lines_are_told_apart_by_place(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    d = Demo(dialog, "box", ["Same", "Same", "Same"])
    d.fill(1)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert d.names == ["Same", "Same"] and d.chosen() == 1
    d.fill(1)
    d.names[1] = "Last"
    d.on["Last"] = True
    d.fill(1)
    press(monkeypatch, dialog, d.control, wx.WXK_UP, alt=True)
    assert d.names == ["Last", "Same"]


def test_a_held_key_removes_once_but_moves_on(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    d = Demo(dialog, "box", ["a", "b", "c", "d"])
    d.fill(0)
    focus_on(monkeypatch, d.control)
    pressed = held(wx.WXK_DELETE, repeat=True)
    d.gestures.on_key(pressed)
    assert d.names == ["a", "b", "c", "d"] and not pressed.GetSkipped() and nvda.said == []      # held: swallowed
    d.gestures.on_key(held(wx.WXK_DELETE))
    assert d.names == ["b", "c", "d"]
    for _ in range(2):
        d.gestures.on_key(held(wx.WXK_DOWN, alt=True, repeat=True))
    assert d.names == ["c", "d", "b"]


def test_an_action_that_does_nothing_says_nothing(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    d = Demo(dialog, "box", ["Wolf", "Boar"])
    d.refuse = "remove"                              # a question answered No, a save that failed
    d.fill(0)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert d.names == ["Wolf", "Boar"] and nvda.said == []
    d.refuse = None
    d.gestures.acts[0] = Act("add", "&Add", lambda: None)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert d.names == ["Boar"]


def test_a_removal_that_did_not_shrink_the_list_says_nothing(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    d = Demo(dialog, "box", ["Wolf", "Boar"])
    d.gestures.bound["remove"] = Act("remove", "&Remove", lambda: None)      # asked, and not done
    d.fill(0)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert nvda.said == []


def test_a_handler_that_speaks_itself_is_not_said_twice(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    d = Demo(dialog, "box", ["Wolf", "Boar"])

    def remove() -> None:
        del d.names[d.chosen()]
        d.fill(0)
        speech.answer("gone for good")
    d.gestures.bound["remove"] = Act("remove", "&Remove", remove)
    d.fill(1)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert nvda.said == ["gone for good"] and d.chosen() == 0


def test_a_line_the_bot_says_while_a_question_is_open_does_not_hide_the_result(
        dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """A confirmation keeps the window's events going: the bot's lines and the chat's, which are said
    when they arrive, come in while the handler waits. Only what the handler itself answered counts."""
    nvda = listen(monkeypatch)
    d = Demo(dialog, "box", ["Wolf", "Boar"])

    def remove() -> None:
        speech.speak("The bot found a chest.")              # arrives while the question is open
        del d.names[d.chosen()]
        d.fill(0)
    d.gestures.bound["remove"] = Act("remove", "&Remove", remove)
    d.fill(1)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert nvda.said == ["The bot found a chest.", "Removed: Boar, on."] and d.chosen() == 0
    answered = speech.answers
    speech.speak("A chat line.")
    assert speech.answers == answered                       # said, but not an answer


def test_an_answer_is_counted_and_said_whatever_is_said_meanwhile(monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    before = speech.answers
    assert speech.answer("Done.", interrupt=True) is True
    assert speech.answers == before + 1 and nvda.said == ["Done."]
    monkeypatch.setattr(speech, "_dll", None)               # no NVDA: counted all the same, nothing breaks
    assert speech.answer("Done.") is False and speech.answers == before + 2


def test_an_answer_given_by_a_box_is_counted_without_a_word_said(monkeypatch: pytest.MonkeyPatch) -> None:
    """A result told in a box (the screen reader reads it as it opens) is an answer too: nothing is said for it, and
    the list's key adds nothing to it."""
    nvda = listen(monkeypatch)
    before = speech.answers
    speech.answered()
    assert speech.answers == before + 1 and nvda.said == []


def test_a_silent_action_leaves_the_saying_to_the_window_and_still_keeps_the_place(
        dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """An action that says what it did itself, a moment later (a line said at once would be cut by the screen reader
    reading the row it moved to), adds no "Removed: ..." even though a row went; the list stays where it was."""
    nvda = listen(monkeypatch)
    d = Demo(dialog, "box", ["Wolf", "Boar", "Fox"])

    def kept_off() -> None:
        del d.names[d.chosen()]
        d.fill(0)                                           # the window puts the list on the first row, as it does
    d.gestures.bound["remove"] = Act("remove", "&Keep off", kept_off, silent=True)
    d.fill(1)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert texts(d.control) == ["Wolf, on", "Fox, on"] and nvda.said == []
    assert d.chosen() == 1                                  # (the next row, as for any removal)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert d.names == [] and nvda.said == []                # (the last one too: no "The list is empty." added)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)    # nothing is left: that is still said
    assert nvda.said == ["Keep off can't be used now."]


def test_a_window_closed_by_its_own_action_is_left_alone(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    d = Demo(dialog, "box", ["Wolf"])
    d.gestures.bound["edit"] = Act("edit", "&Edit", d.control.Destroy)
    d.fill(0)
    press(monkeypatch, dialog, d.control, wx.WXK_RETURN)         # the action destroyed the list: nothing more is done
    assert not d.gestures.alive() and nvda.said == []


def test_without_nvda_nothing_breaks(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    d = Demo(dialog, "box", ["Wolf", "Boar"])            # conftest: no NVDA dll at all
    d.fill(0)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert d.names == []


def test_a_key_in_another_control_is_left_alone(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    d = Demo(dialog, "box", ["Wolf"])
    field = wx.TextCtrl(dialog)
    d.fill(0)
    assert press(monkeypatch, dialog, field, wx.WXK_DELETE).GetSkipped()
    assert press(monkeypatch, dialog, None, wx.WXK_RETURN).GetSkipped()
    assert d.names == ["Wolf"]


def test_two_lists_in_one_window_each_take_their_own_keys(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    one, two = Demo(dialog, "box", ["a", "b"]), Demo(dialog, "report", ["x", "y"])
    one.fill(0)
    two.fill(1)
    press(monkeypatch, dialog, two.control, wx.WXK_DELETE)
    assert one.names == ["a", "b"] and two.names == ["x"]
    press(monkeypatch, dialog, one.control, wx.WXK_DELETE)
    assert one.names == ["b"] and two.names == ["x"]
    assert [g.control for g in listgestures.lists_in(dialog)] == [one.control, two.control]


def test_a_disabled_list_does_nothing(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    d = Demo(dialog, "box", ["Wolf", "Boar"])
    d.fill(0)
    d.control.Disable()
    assert not d.gestures.available(d.gestures.acts[-1])
    d.gestures.invoke(d.gestures.acts[-1])
    assert d.names == ["Wolf", "Boar"] and nvda.said == ["Remove can't be used now."]


def test_an_action_the_window_has_made_unavailable_says_so(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    busy = [True]
    d = Demo(dialog, "box", ["Wolf"])
    d.gestures.acts[-1] = Act("remove", "&Remove", d.remove, can=lambda: not busy[0])
    d.gestures.bound["remove"] = d.gestures.acts[-1]
    d.fill(0)
    menus = menu_of(monkeypatch)
    event = press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert not event.GetSkipped() and nvda.said == ["Remove can't be used now."] and d.names == ["Wolf"]
    d.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
    assert dict((label.split("\t")[0], on) for label, _h, on in menus[0])["&Remove"] is False
    busy[0] = False
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert d.names == []


# ------------------------------------------------------------------------------ the double click and Enter
def test_enter_and_the_double_click_each_act_once(demo: Demo, dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    demo.fill(1)
    press(monkeypatch, dialog, demo.control, wx.WXK_RETURN)
    assert demo.log == ["edit 1"]                                  # Enter was taken: no second action from the control
    if isinstance(demo.control, wx.ListCtrl):
        event: Any = wx.ListEvent(wx.wxEVT_LIST_ITEM_ACTIVATED, demo.control.GetId())
    else:
        event = wx.CommandEvent(wx.wxEVT_LISTBOX_DCLICK, demo.control.GetId())
    event.SetEventObject(demo.control)
    demo.control.GetEventHandler().ProcessEvent(event)
    assert demo.log == ["edit 1", "edit 1"]


def test_the_action_of_enter_can_be_one_of_the_lists_own(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    box = wx.ListBox(dialog, choices=["one", "two"])
    box.SetSelection(1)
    seen: list[int] = []
    gestures = ListGestures(box, [Act("", "Move to Mute List", lambda: seen.append(box.GetSelection()), enter=True,
                                      also=("right",)),
                                  Act("remove", "Remove", lambda: None)])
    press(monkeypatch, dialog, box, wx.WXK_RETURN)
    press(monkeypatch, dialog, box, wx.WXK_RIGHT, alt=True)
    assert seen == [1, 1]
    assert gestures.key_text(gestures.acts[0]) == "Enter" and gestures.key_text(gestures.acts[1]) == "Delete"


# ------------------------------------------------------------------------------ the menu
def test_the_menu_holds_every_action_with_its_key_and_greys_what_cannot_be_done(
        demo: Demo, dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    menus = menu_of(monkeypatch)
    demo.fill(0)
    demo.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
    assert [(label, on) for label, _handler, on in menus[0]] == [
        ("&Add...\tCtrl+N", True), ("&Edit...\tEnter", True), ("Re&name...\tF2", True),
        ("Enable/&disable\tCtrl+Space", True), ("Move &up\tAlt+Up", False), ("Move do&wn\tAlt+Down", True),
        ("&Remove\tDelete", True)]
    assert demo.gestures.labels() == ["&Add...", "&Edit...", "Re&name...", "Enable/&disable", "Move &up",
                                      "Move do&wn", "&Remove"]
    menus[0][-1][1](wx.CommandEvent())                               # choosing an entry does the action
    assert demo.names == ["Boar", "Fox"]


def test_the_menu_on_an_empty_list_says_so_instead_of_opening_a_dead_menu(dialog: Any,
                                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    menus = menu_of(monkeypatch)
    d = Demo(dialog, "box", [])
    d.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
    assert len(menus) == 1 and [on for _l, _h, on in menus[0]][0] is True        # Add can be used: the menu opens
    d2 = Demo(dialog, "box", [])
    d2.gestures.acts[:] = [a for a in d2.gestures.acts if a.kind != "add"]
    d2.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
    assert len(menus) == 1 and nvda.said == ["The list is empty."]


def test_a_right_click_chooses_the_row_and_a_click_on_nothing_or_the_menu_key_keeps_the_choice(
        dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    menu_of(monkeypatch)
    d = Demo(dialog, "box", ["Wolf", "Boar", "Fox"])
    d.control.SetSize(wx.Size(200, 150))
    d.fill(0)
    where = d.control.ClientToScreen(wx.Point(5, 3))
    d.gestures.rows.hit = lambda point: 2                            # the pointer is over the third row
    d.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, where))
    assert d.chosen() == 2
    d.gestures.rows.hit = lambda point: -1                           # over empty space
    d.fill(1)
    d.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, where))
    assert d.chosen() == 1
    d.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))      # the Applications key
    assert d.chosen() == 1


def test_a_label_and_a_key_that_change_while_the_window_is_open_are_read_when_the_menu_opens(
        dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    menus = menu_of(monkeypatch)
    box = wx.ListBox(dialog, choices=["one"])
    box.SetSelection(0)
    now = {"keys": "Ctrl+E", "label": "&Edit"}
    g = ListGestures(box, [Act("edit", lambda: now["label"], lambda: None, shown=lambda: now["keys"] or None),
                           Act("add", "&New plan", lambda: None, bound=False, shown=lambda: now["keys"])])
    g.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
    assert [label for label, _h, _on in menus[0]] == ["&Edit\tCtrl+E", "&New plan\tCtrl+E"]
    now.update(keys="", label="&Change")
    g.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
    assert [label for label, _h, _on in menus[1]] == ["&Change\tEnter", "&New plan"]


def test_a_key_the_window_owns_is_only_written_in_the_menu(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    box = wx.ListBox(dialog, choices=["one"])
    box.SetSelection(0)
    ran: list[str] = []
    ListGestures(box, [Act("add", "&New plan", lambda: ran.append("new"), bound=False, shown="Ctrl+N")])
    assert press(monkeypatch, dialog, box, ord("N"), ctrl=True).GetSkipped() and ran == []


def test_menu_by_the_keyboard_opens_the_menu_of_the_focused_list(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    menus = menu_of(monkeypatch)
    d = Demo(dialog, "box", ["Wolf"])
    d.fill(0)
    event = wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, d.control.GetId(), wx.DefaultPosition)
    event.SetEventObject(d.control)
    d.control.GetEventHandler().ProcessEvent(event)
    assert len(menus) == 1


def test_a_window_closed_during_the_menu_is_left_alone(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    d = Demo(dialog, "box", ["Wolf"])
    d.fill(0)
    d.control.Destroy()
    d.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))     # no error
    assert not d.gestures.alive() and listgestures.lists_in(dialog) == []


def test_the_menu_gives_the_focus_back_to_the_list(dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    d = Demo(dialog, "box", ["a", "b"])
    d.fill(0)
    given = where_focus_goes(monkeypatch, list=d.control)
    choose_in_menu(d.control, monkeypatch, "Remove")
    assert d.names == ["b"] and given == ["list"]           # (on the list after the menu closed, as before it opened)


def test_an_entry_that_takes_the_focus_elsewhere_keeps_it_there_and_only_that_entry(
        dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The Silencer's Add goes to the Sound ID box, the market's Search to its results: the menu may not
    pull the focus back to the list when it closes. The other entries of the same menu still do."""
    listen(monkeypatch)
    d = Demo(dialog, "box", ["a", "b"])
    field = wx.TextCtrl(dialog)
    d.gestures.acts.insert(0, Act("", "&Go", lambda: field.SetFocus(), moves_focus=True, needs_row=False))
    d.fill(0)
    given = where_focus_goes(monkeypatch, list=d.control, field=field)
    choose_in_menu(d.control, monkeypatch, "Go")
    assert given == ["field"]
    given.clear()
    choose_in_menu(d.control, monkeypatch, "Remove")                    # the next time the menu is opened: back to normal
    assert given == ["list"] and d.names == ["b"]
    given.clear()
    d.gestures.acts[0] = Act("", "&Go", lambda: False, moves_focus=True, needs_row=False)
    choose_in_menu(d.control, monkeypatch, "Go")                        # it did nothing (a question answered No): not moved
    assert given == ["list"]


def listen_to_choices(demo: Demo) -> list[int]:
    """The rows a window is told were chosen (what a window binds to show something about the chosen entry)."""
    told: list[int] = []

    def report_row(event: Any) -> None:
        told.append(event.GetIndex())

    def box_row(event: Any) -> None:
        told.append(event.GetInt())
    if isinstance(demo.control, wx.ListCtrl):
        demo.control.Bind(wx.EVT_LIST_ITEM_SELECTED, report_row)
    else:
        demo.control.Bind(wx.EVT_LISTBOX, box_row)
    return told


def test_the_place_kept_after_a_removal_is_told_to_the_window_like_the_arrow_keys_do(
        demo: Demo, dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The Plans list's summary follows the chosen plan through that event: a window that fills its list again
    after a removal (and chooses the first row, with its own summary) is put back where the key keeps the
    place, and must be told, or the summary would describe another entry than the one chosen."""
    listen(monkeypatch)
    demo.fill(1)
    told = listen_to_choices(demo)
    press(monkeypatch, dialog, demo.control, wx.WXK_DELETE)         # Boar goes; the window chooses row 0; the key: Fox, row 1
    assert demo.names == ["Wolf", "Fox"] and demo.chosen() == 1
    assert told and told[-1] == 1


def test_a_right_click_chooses_the_row_and_tells_the_window(demo: Demo, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    demo.fill(0)
    menu_of(monkeypatch)

    def third_row(point: Any) -> int:
        return 2
    monkeypatch.setattr(demo.gestures.rows, "hit", third_row)
    told = listen_to_choices(demo)
    event = wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, demo.control.GetId(), wx.Point(5, 5))
    demo.gestures.on_menu(event)
    assert demo.chosen() == 2 and told and told[-1] == 2


def test_a_list_that_asks_nothing_of_the_choice_is_not_disturbed_by_it(demo: Demo, dialog: Any,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    demo.fill(2)
    press(monkeypatch, dialog, demo.control, wx.WXK_DELETE)         # no handler bound to the choice: nothing breaks
    assert demo.names == ["Wolf", "Boar"] and demo.chosen() == 1


def test_the_menu_of_an_empty_list_offers_add_and_the_list_keeps_the_focus(
        dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    d = Demo(dialog, "box", [])
    given = where_focus_goes(monkeypatch, list=d.control)
    choose_in_menu(d.control, monkeypatch, "Add...")
    assert d.names == ["new0"] and given == ["list"]


# ------------------------------------------------------------------------------ real events and the registry
def test_a_real_key_event_reaches_the_list_through_the_window_and_the_rest_goes_on(
        dialog: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    other: list[int] = []

    def windows_own(event: Any) -> None:
        other.append(event.GetKeyCode())
        event.Skip()
    dialog.Bind(wx.EVT_CHAR_HOOK, windows_own)                                          # bound first
    d = Demo(dialog, "box", ["Wolf", "Boar"])
    d.fill(0)
    press(monkeypatch, dialog, d.control, wx.WXK_DELETE)
    assert d.names == ["Boar"] and other == []                                          # taken by the list
    press(monkeypatch, dialog, d.control, wx.WXK_ESCAPE)
    assert other == [wx.WXK_ESCAPE]                                                     # not the list's: passed on


def test_a_window_opened_and_closed_twice_keeps_nothing_of_the_first(monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    app = wx.GetApp() or wx.App(False)
    firsts: list[ListGestures] = []
    for _turn in range(2):
        window = wx.Dialog(None)
        d = Demo(window, "box", ["Wolf"])
        assert listgestures.lists_in(window) == [d.gestures]
        firsts.append(d.gestures)
        window.Destroy()
        app.ProcessPendingEvents()
        wx.SafeYield()
        assert listgestures.lists_in(window) == []
    assert not firsts[0].alive() and not firsts[1].alive()
    gc.collect()


def test_gestures_of_finds_the_lists_of_a_window_and_not_other_controls(dialog: Any) -> None:
    d = Demo(dialog, "box", ["Wolf"])
    assert listgestures.gestures_of(d.control) is d.gestures
    assert listgestures.gestures_of(wx.ListBox(dialog)) is None
    assert listgestures.lists_in(wx.Dialog(None)) == []


def test_the_texts_helper_reads_both_kinds_of_list(dialog: Any) -> None:
    box = Demo(dialog, "box", ["a", "b"])
    report = Demo(dialog, "report", ["a", "b"])
    assert texts(box.control) == ["a, on", "b, on"] and texts(report.control) == ["a", "b"]
    assert report.gestures.rows.text(1) == "b, on"
    assert isinstance(key_event(wx.WXK_DELETE, ctrl=True), wx.KeyEvent)


def test_the_phrase_for_a_key_that_cannot_be_used_is_translated_with_the_action_in_it() -> None:
    assert i18n._("{action} can't be used now.", action="Remove") == "Remove can't be used now."


@pytest.mark.parametrize("code", CODES)
def test_what_is_said_for_an_action_has_no_alt_letter_in_any_language(code: str) -> None:
    """Spanish, Turkish, Portuguese and Urdu write many labels as "Text (&X)": the action named in "can't be
    used now" must not read the bracket out."""
    from test_list_gestures_windows import MENUS
    labels = {label for menus in MENUS.values() for _name, shown in menus for label in shown}
    msgids = labels | {label.removesuffix("...") for label in labels}           # (the dots are added to the msgid)
    i18n.load(code)
    try:
        for msgid in msgids:
            said = listgestures.spoken(i18n._(msgid))
            assert said and "&" not in said and "(&" not in said and not said.endswith("..."), (code, msgid, said)
    finally:
        i18n.load("en")
