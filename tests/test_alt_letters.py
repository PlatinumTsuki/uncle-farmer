"""Every Alt letter is used once on what a player sees at once, in English: a window's tab with the
buttons and tab titles round it, a menu, the main window's tab with the menu bar's titles, each window in each
state it can be in. Alt+letter reaches one control only, so a letter used twice leaves the other one out of
reach (or makes the focus go round the two). The same is checked for the other languages in
test_alt_letters_languages.py.

The test also fails when it did not see something: a window class nobody builds, a label with a letter that no
window shows, a box hidden in every state tried (REGISTER_HELP in alt_survey.py says how to register one)."""

from __future__ import annotations

import ast
import re
import textwrap
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from alt_letters import (
    Box, ampersand_lines, clash_lines, entries_with_ampersand, labels_of, list_menu_views, repeated, views,
    window_views, windows)
from alt_rules import ampersand_problem, free_letters, letter_of
from alt_sources import (
    MOST_WAYS, Source, entry_ways, hand_menus, lettered_msgids, list_sites, menu_views, message_boxes)
from alt_survey import (
    CHAT_LINE, LIST_MENU, MENU_VIEWS, NOTHING_TO_DO, STATES, Survey, built_survey, classes_never_built, classes_of,
    english_plain_texts, gui_window_classes, guards,
    hidden_never_shown, label_is_shown, letterless_menu_lines, lettering_report, lettering_text, lists_never_built,
    more_windows, no_states, problems, reached, registry_problems, report)

wx = pytest.importorskip("wx")

Views = list[tuple[str, list[str]]]          # (where, labels) of each view, as the survey keeps them


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    try:
        window = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


def these_windows(found: dict[str, Callable[[], Any]]) -> Callable[[Any], dict[str, Callable[[], Any]]]:
    """A stand-in for windows() that gives only these."""
    return lambda _top: found


# ------------------------------------------------------------------------ what a letter is
def test_the_letter_is_the_one_after_the_first_single_ampersand() -> None:
    assert letter_of("&Attack style:") == "a"
    assert letter_of("Fight &back") == "b"
    assert letter_of("Rock && &Roll") == "r"
    assert letter_of("Delete (&1)") == "1"
    assert letter_of("Trailing &") is None
    assert letter_of("No letter") is None
    assert letter_of("Fire & forget") is None                 # an & before a space gives no letter


def test_turkish_dotted_and_dotless_i_are_one_letter() -> None:
    assert letter_of("&İsimler") == letter_of("Takım davetler&ini") == "i"
    assert letter_of("&Isı") == letter_of("&ısı") == letter_of("&İsim") == "i"


def test_an_accented_letter_is_not_the_bare_one() -> None:
    assert letter_of("&Éditer") == "é" != letter_of("&Editer")


def test_an_ampersand_that_is_no_letter_is_said_so() -> None:
    assert ampersand_problem("&Open") is None
    assert ampersand_problem("Fire && forget") is None
    assert "before ' '" in (ampersand_problem("Fire & forget") or "")
    assert "ends with an &" in (ampersand_problem("Trailing &") or "")
    assert "2 single &s" in (ampersand_problem("&Open and &close") or "")
    assert ampersand_lines([("Dialog", ["&Open", "Fire & forget"])]) == [
        "Dialog: 'Fire & forget' has an & before ' ', which is no letter (write && for a visible &)"]


def test_the_letters_a_label_could_take_are_those_of_its_words_that_nobody_uses() -> None:
    assert free_letters("&Save", {"s", "l"}) == ["a", "v", "e"]
    assert free_letters("Re&set now", {"r", "e", "s", "t", "n"}, 2) == ["o", "w"]


# ------------------------------------------------------------------------ what a view holds
def test_a_letter_used_twice_is_found_on_the_tab_that_has_it_with_the_buttons_round_the_tabs(frame: Any) -> None:
    dialog = wx.Dialog(frame)
    book = wx.Notebook(dialog)
    first, second = wx.Panel(book), wx.Panel(book)
    book.AddPage(first, "One")
    book.AddPage(second, "Two")
    wx.CheckBox(first, label="&Open")
    wx.CheckBox(first, label="F&ull")
    wx.CheckBox(second, label="&Open")
    wx.CheckBox(second, label="Re&set")
    wx.Button(dialog, label="&Save")
    wx.Button(dialog, label="C&lose")
    try:
        by_page = dict(views(dialog))
        assert repeated(by_page["Dialog / One"]) == {}
        assert repeated(by_page["Dialog / Two"]) == {"s": ["&Save", "Re&set"]}
        assert clash_lines(list(views(dialog))) == [
            "Dialog / Two: Alt+S is '&Save' and 'Re&set' ('&Save' could use a, v, e; 'Re&set' could use r, e, t)"]
    finally:
        dialog.Destroy()


def test_a_radio_box_gives_its_label_and_each_choice_a_letter(frame: Any) -> None:
    dialog = wx.Dialog(frame)
    box = wx.RadioBox(dialog, label="&Speed", choices=["&Fast", "&Slow"])
    try:
        assert labels_of(box) == ["&Speed", "&Fast", "&Slow"]
        assert [line.split(" (")[0] for line in clash_lines(list(views(dialog)))] == [
            "Dialog: Alt+S is '&Speed' and '&Slow'"]
    finally:
        dialog.Destroy()


def test_a_tab_title_shares_the_letters_of_its_page(frame: Any) -> None:
    dialog = wx.Dialog(frame)
    book = wx.Notebook(dialog)
    first, second = wx.Panel(book), wx.Panel(book)
    book.AddPage(first, "&Pages")
    book.AddPage(second, "Other")
    wx.CheckBox(first, label="&Print")
    wx.CheckBox(second, label="&Zoom")
    try:
        found = dict(views(dialog))
        assert repeated(found["Dialog / &Pages"]) == {"p": ["&Pages", "&Print"]}
        assert repeated(found["Dialog / Other"]) == {}              # the title is on this page's view, the clash is not
    finally:
        dialog.Destroy()


def test_the_titles_of_one_notebook_are_not_mixed_into_another_notebooks_pages(frame: Any) -> None:
    dialog = wx.Dialog(frame)
    one, two = wx.Notebook(dialog), wx.Notebook(dialog)
    for book, title in ((one, "&Pages"), (two, "Other")):
        page = wx.Panel(book)
        book.AddPage(page, title)
        wx.CheckBox(page, label="&Print" if book is two else "&Zoom")
    try:
        assert clash_lines(list(views(dialog))) == []
    finally:
        dialog.Destroy()


def test_a_hidden_control_is_set_apart_and_counts_once_it_is_shown(frame: Any) -> None:
    dialog = wx.Dialog(frame)
    wx.CheckBox(dialog, label="&Open")
    late = wx.CheckBox(dialog, label="O&ption")
    late.Hide()
    inside = wx.Panel(dialog)
    wx.Button(inside, label="Bo&x")
    inside.Hide()
    hidden: list[str] = []
    try:
        assert dict(views(dialog, "dialog", hidden)) == {"dialog": ["&Open"]}
        assert sorted(hidden) == ["Bo&x", "O&ption"]                  # also what a hidden panel holds
        late.Show()
        assert dict(views(dialog, "dialog")) == {"dialog": ["&Open", "O&ption"]}
    finally:
        dialog.Destroy()


def test_a_visible_but_greyed_control_still_counts(frame: Any) -> None:
    dialog = wx.Dialog(frame)
    wx.CheckBox(dialog, label="&Open")
    greyed = wx.Button(dialog, label="&Option")
    greyed.Disable()
    try:
        assert clash_lines(list(views(dialog))) == [
            "Dialog: Alt+O is '&Open' and '&Option' ('&Open' could use p, e, n; '&Option' could use p, t, i, n)"]
    finally:
        dialog.Destroy()


def test_a_choice_entry_with_an_ampersand_is_found(frame: Any) -> None:
    dialog = wx.Dialog(frame)
    wx.Choice(dialog, choices=["&Fast", "Slow", "Gems & shards"])
    wx.ListBox(dialog, choices=["Fa&ke"])
    try:
        assert entries_with_ampersand(dialog) == ["&Fast", "Fa&ke"]       # & + space is only text, not a letter
    finally:
        dialog.Destroy()


def test_a_menu_entry_with_no_letter_is_found() -> None:
    found = Survey("en", views=[("menu Tools", ["&Gem Maker", "Sound Silencer"]), ("a window", ["Close"])],
                   menus={"menu Tools"})
    assert letterless_menu_lines(found) == ["menu Tools: 'Sound Silencer' has no Alt letter"]


# ------------------------------------------------------------------------ the boxes that could have a letter (a report)
def test_a_check_box_and_a_button_give_their_label_as_a_box_and_the_other_controls_do_not(frame: Any) -> None:
    dialog = wx.Dialog(frame)
    check = wx.CheckBox(dialog, label="Sound on")
    button = wx.Button(dialog, label="Go")
    save = wx.Button(dialog, wx.ID_OK, "Save")
    cancel = wx.Button(dialog, wx.ID_CANCEL, "Cancel")
    text = wx.StaticText(dialog, label="Volume")
    try:
        assert all(type(labels_of(box)[0]) is Box for box in (check, button))
        assert all(type(labels_of(other)[0]) is str for other in (save, cancel, text))        # standard buttons, texts
        assert labels_of(check) == ["Sound on"] and labels_of(save) == ["Save"]               # a Box is its text
        assert Box("&Open") == "&Open" and hash(Box("Go")) == hash("Go") and letter_of(Box("&Open")) == "o"
    finally:
        dialog.Destroy()


def test_a_box_without_a_letter_that_has_a_free_one_is_listed_with_its_letters() -> None:
    found: Views = [("Settings / One", [Box("&Save"), Box("Show hints"), "Plan"]), ("Settings / Two", [Box("Show hints")])]
    assert lettering_report(found) == ["'Show hints' (Settings) could take h, o, w, i, n, t"]


def test_a_text_a_menu_entry_and_a_box_with_a_letter_are_never_listed() -> None:
    found: Views = [("Window", ["Plain text", "Other", Box("&Done")]), ("menu File", ["Open", "Close"])]
    assert lettering_report(found) == []
    assert lettering_report([]) == [] and lettering_report([("Window", [])]) == []        # nothing to say is no failure


def test_a_box_written_twice_on_a_page_needs_two_texts_first_but_a_tab_title_of_its_word_does_not_count() -> None:
    twice: Views = [("Dialog / Potions", [Box("Set it"), Box("Set it")])]
    assert lettering_report(twice) == [
        "'Set it' is written twice on a page of Dialog: it needs two different texts before it can have a letter"]
    titled: Views = [("Dialog / Team", ["Team", Box("Team")])]
    assert lettering_report(titled) == ["'Team' (Dialog) could take t, e, a, m"]


def test_a_letter_taken_on_any_page_of_a_box_is_not_offered() -> None:
    found: Views = [("Window / One", [Box("Alpha")]), ("Window / Two", [Box("Alpha"), "&Apple"])]
    assert lettering_report(found) == ["'Alpha' (Window) could take l, p, h"]


def test_the_boxes_left_out_on_purpose_and_the_ones_built_from_a_name_are_not_listed() -> None:
    found: Views = [("Window", [Box("Close"), Box("1.5x card (none in the bag)"), Box("Rest")])]
    cards = [re.compile(r".* \(none in the bag\)")]
    assert lettering_report(found, known={"Close"}, fielded=cards) == ["'Rest' (Window) could take r, e, s, t"]
    assert len(lettering_report(found)) == 3


def test_two_boxes_that_could_take_only_the_same_letter_are_not_both_listed() -> None:
    """Only one of them can have it: listing both would promise a letter nobody can give twice."""
    found: Views = [("Window", [Box("Zz"), Box("Zzz")])]
    assert lettering_report(found) == ["'Zz' (Window) could take z"]


def test_the_letters_offered_are_unaccented_unless_the_language_has_the_keys() -> None:
    found: Views = [("Window", [Box("é")])]
    assert lettering_report(found) == []
    assert lettering_report(found, accents=True) == ["'é' (Window) could take é"]


def test_the_report_text_says_what_could_have_a_letter_and_how_many_are_left_out_on_purpose() -> None:
    views: Views = [("Window / A", [Box("&Un"), Box("Deux"), Box("Fermer")])]
    said = lettering_text(Survey("fr", views=views, on_purpose={"Fermer"})).splitlines()
    assert said[0].startswith("Alt letters, fr:") and said[0].endswith(": 1")
    assert said[1] == "  'Deux' (Window) could take d, e, x"                  # (not u: "&Un" has it)
    assert said[2].startswith("1 more are left without one on purpose")
    nothing = lettering_text(Survey("en", views=[("Window", [Box("&Un")])]))
    assert nothing == "Alt letters, en: every check box and button that could have a letter has one"


def test_a_box_that_could_take_a_letter_only_in_a_language_says_there_is_nothing_to_do() -> None:
    """Its English text has no letter and a translation never adds an &: the line is there, marked, and not counted."""
    found: Views = [("Window", [Box("Mahfooz"), Box("Rest")])]
    assert lettering_report(found, english_plain={"Mahfooz"}) == [
        "'Mahfooz' (Window) could take m, a, h, f, o, z" + NOTHING_TO_DO, "'Rest' (Window) could take r, e, s, t"]
    opening: Views = [("Window", [Box("Copy..."), Box("Copy…")])]                  # (a button that opens a window)
    assert [line.endswith(NOTHING_TO_DO) for line in lettering_report(opening, english_plain={"Copy"})] == [True, True]
    shared: Views = [("Window", [Box("Zz"), Box("Zzz")])]
    assert lettering_report(shared, english_plain={"Zz"}) == [               # (it takes no letter from the other box)
        "'Zz' (Window) could take z" + NOTHING_TO_DO, "'Zzz' (Window) could take z"]
    said = lettering_text(Survey("fr", views=[("Window / A", [Box("&Un"), Box("Deux"), Box("Trois")])],
                                 english_plain={"Deux"})).splitlines()
    assert said[0].endswith(": 1") and said[1].startswith("  'Trois'")       # only what can be done is counted
    assert said[2] == "  'Deux' (Window) could take d, e, x" + NOTHING_TO_DO
    only = lettering_text(Survey("fr", views=[("Window", [Box("Deux")])], english_plain={"Deux"}))
    assert only.startswith("Alt letters, fr: every check box and button that could have a letter has one")


def test_the_texts_whose_english_has_no_letter_are_the_plain_texts_translated_in_a_language() -> None:
    from unclefarmer import i18n
    assert english_plain_texts("en") == set()                          # in English a box without a letter can have one
    i18n.load("fr")
    try:
        plain = english_plain_texts("fr")
        assert i18n._("Close") in plain and i18n._("Cancel") in plain
        # a text with a letter that a translation dropped (no letter of its words was free) reads like the plain text
        # of the same words, but its English text has a letter: it is never one of them
        dropped = {i18n._(msgid) for msgid, _where in lettered_msgids() if letter_of(i18n._(msgid)) is None}
        assert not dropped & plain
    finally:
        i18n.load("en")


# ------------------------------------------------------------------------ building the windows
def test_a_window_that_fails_to_build_fails_the_test(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    import alt_letters

    def broken() -> Any:
        raise ValueError("boom")
    monkeypatch.setattr(alt_letters, "windows", these_windows({"broken": broken}))
    with pytest.raises(ValueError, match="boom"):
        window_views(frame)


def test_each_window_is_looked_at_in_its_other_states_and_then_destroyed(frame: Any) -> None:
    made: list[Any] = []

    def make() -> Any:
        made.append(wx.Dialog(frame))
        wx.CheckBox(made[-1], label="&Open")
        return made[-1]
    seen: list[str] = []

    def inspect(name: str, window: Any) -> list[tuple[str, list[str]]]:
        seen.append(name)
        return [(name + " [shown otherwise]", ["&Other"])]
    found = window_views(frame, only=["extra one"], extra={"extra one": make}, inspect=inspect)
    assert found == [("extra one", ["&Open"]), ("extra one [shown otherwise]", ["&Other"])]
    assert seen == ["extra one"] and (not made[0] or made[0].IsBeingDeleted())


def test_two_windows_with_one_name_are_refused(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    import alt_letters
    def make() -> Any:
        return wx.Dialog(frame)
    monkeypatch.setattr(alt_letters, "windows", these_windows({"one": make}))
    with pytest.raises(ValueError, match="'one'"):
        window_views(frame, extra={"one": make})


def test_no_window_of_more_windows_has_the_name_of_one_of_windows(frame: Any) -> None:
    assert set(windows(frame)) & set(more_windows(frame)) == set()


def test_the_classes_of_a_window_include_the_pages_and_the_bases_inside_it(frame: Any) -> None:
    from unclefarmer.gui import common
    window = common.Dialog(frame, title="A window")
    try:
        common.page(common.tabs(window), "A tab")
        found = classes_of(window)
        assert {common.Dialog, common.Page, wx.Notebook, wx.Dialog} <= found
    finally:
        window.Destroy()


# ------------------------------------------------------------------------ what the survey must not miss
def test_a_label_with_fields_or_an_ellipsis_is_found_among_the_labels_shown() -> None:
    shown = {"&Add a turret...", "Open &fire up to 3 tiles early", "Hello &world", "&Update now"}
    assert label_is_shown("&Add a turret", shown)
    assert label_is_shown("Open &fire up to {n} tiles early", shown)
    assert label_is_shown("Hello &world", shown)
    assert not label_is_shown("&Something else", shown)
    assert not label_is_shown("Open &fire up to {n} tiles late", shown)


def test_a_window_class_that_nothing_builds_is_found() -> None:
    from unclefarmer.gui import chat
    everything = set(gui_window_classes())
    assert chat.ChatSettings in everything
    assert classes_never_built(Survey("en", classes=everything)) == []
    assert classes_never_built(Survey("en", classes=everything - {chat.ChatSettings})) == [
        "unclefarmer.gui.chat.ChatSettings"]


def test_a_box_hidden_in_every_state_is_found_and_one_shown_in_a_state_is_not(frame: Any,
                                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    dialog = wx.Dialog(frame)
    late = wx.CheckBox(dialog, label="&Option")
    late.Hide()
    wx.CheckBox(dialog, label="Plain")
    plain = wx.CheckBox(dialog, label="No letter")
    plain.Hide()
    try:
        found = Survey("en")
        found.note("a window", dialog)
        assert hidden_never_shown(found) == ["Dialog hides '&Option' in every state tried"]    # "No letter" has none

        def show_it(window: Any) -> Iterator[str]:
            late.Show()
            yield "option shown"
        monkeypatch.setitem(STATES, "a window", show_it)
        again = Survey("en")
        more = again.note("a window", dialog)
        assert hidden_never_shown(again) == []
        assert more == [("a window [option shown]", ["&Option", "Plain"])]
    finally:
        dialog.Destroy()


def test_a_state_that_opens_a_window_and_leaves_it_open_fails(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    dialog = wx.Dialog(frame)
    leaked: list[Any] = []

    def opens_a_window(_window: Any) -> Iterator[str]:
        leaked.append(wx.Frame(None))
        yield "opened"
    monkeypatch.setitem(STATES, "a window", opens_a_window)
    try:
        with pytest.raises(AssertionError, match="opened a window"):
            Survey("en").note("a window", dialog)
    finally:
        for window in leaked:
            window.Destroy()
        dialog.Destroy()


def test_a_state_for_a_window_that_does_not_exist_is_found(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(STATES, "no such window", no_states)
    assert registry_problems(Survey("en", names={"market", "chat"})) == [
        "STATES has 'no such window', no window of that name is built"]


def function_of(code: str) -> ast.FunctionDef:
    function = ast.parse(textwrap.dedent(code)).body[0]
    assert isinstance(function, ast.FunctionDef)
    return function


def test_the_menus_made_by_hand_and_the_message_boxes_are_read_from_the_source() -> None:
    menus = hand_menus()
    assert menus["gui/chat.py: message_menu"] == ["&Reply", "&Private message to this player", "Add to &filter list",
                                                  "Read in a &text box", "&Copy"]
    boxes = message_boxes()
    assert len(boxes) >= 2 and all(len(ids) >= 2 for ids in boxes.values())
    assert "&Cancel the shutdown" in [msgid for ids in boxes.values() for msgid in ids]
    assert "&Gem Maker" in dict(lettered_msgids())                        # a label of a menu table (N_)


def test_a_menu_that_is_one_entry_or_another_is_read_as_each_menu_it_can_be() -> None:
    function = function_of('''
        def context_menu(muted):
            actions = [(_("Move to &Sounds") if muted else _("Move to &Mute"), lambda: _("A &callback text")),
                       (_("Re&name"), None)]
            for label, action in actions:
                menu.Append(wx.ID_ANY, label)
            if line:
                menu.Append(wx.ID_ANY, _("Only if &line"))
            menu.Append(wx.ID_ANY, opens(_("&Open")))
    ''')
    assert entry_ways(function) == [
        ("Move to &Sounds", "Re&name", "Only if &line", "&Open"), ("Move to &Sounds", "Re&name", "&Open"),
        ("Move to &Mute", "Re&name", "Only if &line", "&Open"), ("Move to &Mute", "Re&name", "&Open")]
    # the two Move entries are never in one menu: the same letter on both is no clash
    moves = entry_ways(function_of('''
        def menu(muted):
            menu.Append(wx.ID_ANY, _("Move to &Sounds") if muted else _("Move to &Mute"))
    '''))
    assert moves == [("Move to &Sounds",), ("Move to &Mute",)]
    assert all(repeated(list(way)) == {} for way in moves)


def test_each_way_a_menu_can_be_is_a_view_named_after_what_sets_it_apart() -> None:
    assert menu_views("menu", [("&Open",)]) == {"menu": ["&Open"]}
    assert menu_views("menu", [("&Open", "Save &as"), ("&Open",)]) == {
        "menu (Save &as)": ["&Open", "Save &as"], "menu (without Save &as)": ["&Open"]}
    assert menu_views("menu", [("&A",), ("&B",)]) == {"menu (&A)": ["&A"], "menu (&B)": ["&B"]}


def test_a_text_that_is_not_on_its_way_into_the_menu_is_no_entry() -> None:
    function = function_of('''
        def context_menu(self):
            menu.Append(wx.ID_ANY, _("&Reply"))
            wx.MessageBox(_("Couldn't &do that"))
            self.status.SetValue(_("An error &text"))
            raise ValueError(_("Another &error"))
            def later():
                return _("Inside &a function")
    ''')
    assert entry_ways(function) == [("&Reply",)]


def test_a_menu_with_too_many_conditional_entries_is_refused_and_says_to_split_it() -> None:
    many = "\n".join("            if c%d:\n                menu.Append(wx.ID_ANY, _(\"&Entry %d\"))" % (i, i)
                     for i in range(MOST_WAYS))
    with pytest.raises(ValueError, match="split its menu"):
        entry_ways(function_of("        def menu(self):\n" + many + "\n"))


def test_the_lists_given_the_common_keys_are_read_with_the_class_that_makes_them() -> None:
    found = Source()
    found.read("gui/x.py", ast.parse(textwrap.dedent('''
        class Window:
            def __init__(self):
                self.first = ListGestures(a, [])
                self.second = {n: ListGestures(b, []) for n in names}
                self.third.append(ListGestures(c, []))
                local = EditList(d)
            def menu(self, event):
                menu = wx.Menu()
                menu.Append(wx.ID_ANY, _("&Entry"))
                self.PopupMenu(menu)
            def plain(self):
                self.PopupMenu(menu)
    ''')))
    assert found.lists == {"gui/x.py:4": "Window", "gui/x.py:5": "Window", "gui/x.py:6": "Window"}
    assert list(found.menus) == ["gui/x.py: menu"]                        # builds entries and pops them up


def test_the_lists_of_the_program_are_found_with_the_class_that_makes_them() -> None:
    sites = list_sites()
    assert len(sites) >= 15 and all(sites.values())
    assert "SilencerDialog" in sites.values() and "MainFrame" in sites.values()


def test_a_list_the_program_makes_and_the_survey_did_not_find_is_reported() -> None:
    classes = set(list_sites().values())
    assert lists_never_built(Survey("en", list_classes=set(classes))) == []
    dropped = sorted(classes)[0]
    short = lists_never_built(Survey("en", list_classes=classes - {dropped}))
    assert len(short) == sum(1 for cls in list_sites().values() if cls == dropped)
    assert all("is in no window the survey built" in line and "windows() in tests/alt_letters.py" in line
               and "made in %s " % dropped in line for line in short)


def test_a_window_with_a_list_that_has_the_common_keys_gives_its_menu_and_its_classes(frame: Any) -> None:
    from unclefarmer.gui.common import Dialog
    from unclefarmer.gui.listgestures import Act, ListGestures

    class Helper:                                  # (EditList and SortLists make their lists' keys so)
        def __init__(self, parent: Any) -> None:
            self.box = wx.ListBox(parent, name="Things")
            self.gestures = ListGestures(self.box, [Act("add", "&Add", lambda: None), Act("remove", "&Remove", lambda: None)])

    class Window(Dialog):
        def __init__(self, parent: Any) -> None:
            super().__init__(parent, title="A window")
            self.helper = Helper(self)
    dialog = Window(frame)
    try:
        found = Survey("en")
        found.note("a window", dialog)
        assert {"Window", "Helper"} <= found.list_classes
        assert list_menu_views("a window", dialog) == [("list menu a window: Things", ["&Add", "&Remove"])]
        plain = wx.Dialog(frame)
        try:
            other = Survey("en")
            other.note("plain", plain)
            assert other.list_classes == set()                       # a window with no such list notes nothing
        finally:
            plain.Destroy()
    finally:
        dialog.Destroy()


def test_the_menu_of_a_list_is_judged_as_a_menu_and_an_entry_without_a_letter_in_it_fails() -> None:
    found = Survey("en", views=[("list menu a window: Things", ["&Add", "Remove"])],
                   menus={"list menu a window: Things"})
    assert letterless_menu_lines(found) == ["list menu a window: Things: 'Remove' has no Alt letter"]
    assert all(where.startswith(MENU_VIEWS) for where in found.menus)


def test_a_survey_that_read_almost_nothing_says_what_it_did_not_reach() -> None:
    lines = reached(Survey("en"))
    assert "only 0 views were read" in lines
    assert "only 0 menus of lists with the common keys were read" in lines
    assert any("Pause button" in line for line in lines) and any("'chat'" in line for line in lines)


# ------------------------------------------------------------------------ what the player's text must not become
def reply_bar(window: Any, private: bool) -> tuple[Any, Any]:
    return window.reply_controls[private]


def test_game_text_in_the_chat_is_shown_as_it_is_and_gives_no_alt_letter(frame: Any) -> None:
    window = windows(frame)["chat"]()
    try:
        for private in (False, True):
            window.begin_reply(private, dict(CHAT_LINE))
            label, _cancel = reply_bar(window, private)
            assert label.GetLabelText() == "Replying to Bob: R&C and Tom & Jerry"
            assert letter_of(label.GetLabel()) is None              # not &C: the chat window has no such letter
        window.replies[True] = dict(CHAT_LINE, peer="R&C")
        window.show_conversation()
        assert window.pm_label.GetLabelText() == "Message to R&C:"
        assert letter_of(window.pm_label.GetLabel()) == "g"           # Messa&ge: the label's own letter
        assert window.pm_text.GetName() == "Message to R&C"
    finally:
        window.Destroy()


def test_a_name_with_an_ampersand_in_the_carry_on_window_is_shown_as_it_is(frame: Any) -> None:
    from unclefarmer.gui import carryon
    window = carryon.CarryOnDialog(frame, ["Hero: R&D plan"], 5)
    try:
        texts = [c.GetLabelText() for c in cast("list[Any]", window.GetChildren()) if isinstance(c, wx.StaticText)]
        assert any("Hero: R&D plan" in text for text in texts)
        assert ampersand_lines(list(views(window))) == []
    finally:
        window.Destroy()


def test_a_reader_name_with_an_ampersand_in_the_construction_scan_window_is_shown_as_it_is(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from conftest import stand_in
    from unclefarmer import settings
    from unclefarmer.engine import constructionscan
    from unclefarmer.gui import chores
    report = {"at": "2026-12-01 10:00", "by": "R&D Bob", "by_key": settings.character_profile("Bob", 9, "S1"),
              "rows": [["highland 38 wall", 80.0]]}
    monkeypatch.setattr(chores.constructionscan, "load", stand_in(constructionscan.load, lambda: report))
    window = chores.ConstructionScanDialog(frame, True, settings.character_profile("Hero", 7, "S1"))
    try:
        notes = [c for c in cast("list[Any]", window.GetChildren())
                 if isinstance(c, wx.StaticText) and "This report was read by" in c.GetLabelText()]
        assert len(notes) == 1 and "read by R&D Bob." in notes[0].GetLabelText()
        assert letter_of(notes[0].GetLabel()) is None             # not &D: the window has no such letter
        assert ampersand_lines(list(views(window))) == []
    finally:
        window.Destroy()


# ------------------------------------------------------------------------ the survey, in English
def test_no_alt_letter_is_used_twice_in_english_and_the_survey_missed_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    found = built_survey("en", tmp_path, monkeypatch)
    bad = {**problems(found), **guards(found)}
    assert not bad, report(bad)


def test_the_boxes_that_could_have_a_letter_are_listed_in_english(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The check boxes and buttons of the English windows that have no Alt letter although one of their own words has a
    free one: printed, never a failure (a box may go without a letter, and a full page must not stop a new one).
    uv run pytest tests/test_alt_letters.py -k could_have -n0 -s"""
    text = lettering_text(built_survey("en", tmp_path, monkeypatch))
    print("\n" + text)
    assert text.startswith("Alt letters, en:")


def test_every_popup_menu_is_checked() -> None:
    """A popup menu whose entries are not written in its popup_actions() call has to be listed in
    alt_letters.BUILT_ELSEWHERE, or its Alt letters are not looked at in any language."""
    from alt_letters import BUILT_ELSEWHERE, popup_menus
    written, elsewhere = popup_menus()
    assert len(written) >= 1 and all(written.values())
    assert elsewhere == set(BUILT_ELSEWHERE)


def test_every_list_menu_is_looked_at_and_the_window_it_is_in_is_named(tmp_path: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """The lists with the common keys give their menus to the check themselves: a window's lists are all in
    the views, each under its window's and its own name."""
    found = built_survey("en", tmp_path, monkeypatch)
    listed = [(where, labels) for where, labels in found.views if where.startswith(LIST_MENU)]
    menus = dict(listed)
    assert len(listed) >= 38                      # (some windows have several lists of one name: the Keyboard Manager's tabs)
    assert all(where in found.menus for where in menus)              # judged as menus: an entry with no letter fails
    assert menus["list menu main window: Plans and scripts"][:2] == ["&Run selected", "&Edit"]
    assert menus["list menu chain: Characters, in order"] == ["A&dd...", "Chan&ge...", "Move &up", "Move do&wn", "&Remove"]
    assert menus["list menu disabled items: Items"] == ["&Enable again", "Choose &another...", "&Open where it is set",
                                                        "&Keep disabled"]
    assert all(labels for labels in menus.values())
