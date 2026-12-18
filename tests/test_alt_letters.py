"""Every Alt letter is used once on what a player sees at once, in English: a window's tab with the
buttons round it, a menu, the main window's tab with the menu bar's titles. Alt+letter reaches one
control only, so a letter used twice leaves the other one out of reach (or makes the focus go round
the two). The same is checked for the other languages in test_alt_letters_languages.py."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alt_letters import ASSERTION, clash_lines, every_view, letter_of, repeated, views

wx = pytest.importorskip("wx")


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


def test_the_letter_is_the_one_after_the_first_single_ampersand() -> None:
    assert letter_of("&Attack style:") == "a"
    assert letter_of("Fight &back") == "b"
    assert letter_of("Rock && &Roll") == "r"
    assert letter_of("Trailing &") is None
    assert letter_of("No letter") is None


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
        assert clash_lines(list(views(dialog))) == ["Dialog / Two: Alt+S is '&Save' and 'Re&set'"]
    finally:
        dialog.Destroy()


def test_no_alt_letter_is_used_twice_in_english(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    try:
        found = every_view("en", tmp_path, monkeypatch)
    except ASSERTION as e:
        pytest.skip("no windows here: %s" % e)
    assert len(found) > 80                        # the windows were built, not skipped
    assert clash_lines(found) == []


def test_every_popup_menu_is_checked() -> None:
    """A popup menu whose entries are not written in its popup_actions() call has to be listed in
    alt_letters.BUILT_ELSEWHERE, or its Alt letters are not looked at in any language."""
    from alt_letters import BUILT_ELSEWHERE, popup_menus
    written, elsewhere = popup_menus()
    assert len(written) >= 5 and all(written.values())
    assert elsewhere == set(BUILT_ELSEWHERE)
