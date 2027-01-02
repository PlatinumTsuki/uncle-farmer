# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""Find in the script editor (Ctrl+F, F3, Shift+F3): the match is selected and its line said; case
aside, going round at the ends, and right past an emoji (the box counts it twice)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from unclefarmer import i18n  # noqa: E402
from unclefarmer.gui import main  # noqa: E402
from unclefarmer.gui import scripts as gui_scripts  # noqa: E402

SCRIPT = "# go\U0001F600 farm\ntravel 5121\nFarm minutes=5\n\nsay done farming\n"


def test_the_next_and_the_one_before_go_round() -> None:
    text = "ab AB ab"
    find = gui_scripts.find_in
    assert find(text, "ab", 0) == (0, 2, False) and find(text, "ab", 1) == (3, 5, False)
    assert find(text, "Ab", 7) == (0, 2, True)                      # past the end: from the top
    assert find(text, "ab", 6, back=True) == (3, 5, False)
    assert find(text, "ab", 0, back=True) == (6, 8, True)            # before the start: from the bottom
    assert find(text, "zz", 0) is None and find(text, "", 0) is None and find("", "a", 0) is None
    assert find("a.b", ".", 0) == (1, 2, False)                      # the text itself, not a pattern


def test_the_boxs_positions_count_utf16_units() -> None:
    text = "a\U0001F600b\u4e00"
    assert [gui_scripts.to_box(text, i) for i in range(5)] == [0, 1, 3, 4, 5]
    assert [gui_scripts.from_box(text, p) for p in (0, 1, 3, 4, 5)] == [0, 1, 2, 3, 4]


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


@pytest.fixture
def said(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    heard: list[str] = []
    monkeypatch.setattr(gui_scripts.speech, "speak", lambda text, interrupt=False: heard.append(text))
    monkeypatch.setattr(gui_scripts, "info", lambda _parent, text: heard.append("box: " + text))
    monkeypatch.setattr(gui_scripts, "SAY_LATER_MS", 0)
    return heard


@pytest.fixture
def editor(frame: Any) -> Iterator[Any]:
    d = gui_scripts.ScriptDialog(frame, "")
    d.text.SetValue(SCRIPT)
    d.text.SetInsertionPoint(0)
    yield d
    d.Destroy()


class Entry:
    """Find's box, answered at once."""

    def __init__(self, answer: str | None) -> None:
        self.answer, self.asked = answer, list[str]()

    def __call__(self, _parent: Any, _message: str, _title: str, value: str = "") -> Any:
        self.asked.append(value)
        return self

    def ShowModal(self) -> int:
        return wx.ID_CANCEL if self.answer is None else wx.ID_OK

    def GetValue(self) -> str:
        return self.answer or ""

    def Destroy(self) -> None:
        pass


def key(d: Any, code: int, shift: bool = False, ctrl: bool = False, alt: bool = False) -> None:
    evt = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    evt.SetKeyCode(code)
    evt.SetShiftDown(shift)
    evt.SetControlDown(ctrl)
    evt.SetAltDown(alt)
    d.on_key(evt)


def test_ctrl_f_f3_and_shift_f3(editor: Any, said: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    box = Entry("farm")
    monkeypatch.setattr(wx, "TextEntryDialog", box)
    key(editor, ord("F"), ctrl=True)
    assert editor.text.GetStringSelection() == "farm" and said[-1] == "line 1: # go\U0001F600 farm"
    key(editor, wx.WXK_F3)
    assert editor.text.GetStringSelection() == "Farm" and said[-1] == "line 3: Farm minutes=5"
    key(editor, wx.WXK_F3)
    assert said[-1] == "line 5: say done farming"
    key(editor, wx.WXK_F3)
    assert said[-1] == "from the top, line 1: # go\U0001F600 farm"
    key(editor, wx.WXK_F3, shift=True)
    assert said[-1] == "from the bottom, line 5: say done farming"
    key(editor, wx.WXK_F3, shift=True)
    assert said[-1] == "line 3: Farm minutes=5" and box.asked == [""]


def test_f3_before_any_search_asks_and_a_cancel_says_nothing(editor: Any, said: list[str],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    box = Entry(None)
    monkeypatch.setattr(wx, "TextEntryDialog", box)
    key(editor, wx.WXK_F3)
    assert box.asked == [""] and said == [] and editor.wanted == ""
    box.answer = "travel"
    key(editor, wx.WXK_F3, shift=True)
    assert said == ["from the bottom, line 2: travel 5121"]


def test_the_text_changed_between_two_f3_and_not_found(editor: Any, said: list[str],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    box = Entry("done")
    monkeypatch.setattr(wx, "TextEntryDialog", box)
    editor.on_find(None)
    editor.text.SetValue("say hi\n")
    editor.find_again()
    assert said[-1] == "box: done not found"
    editor.text.SetValue("\nsay done\n")
    editor.find_again()
    assert said[-1].endswith("line 2: say done") and editor.text.GetStringSelection() == "done"
    box.answer = "nothing"
    editor.on_find(None)
    assert box.asked == ["", "done"] and said[-1] == "box: nothing not found"       # the last one is offered


@pytest.mark.parametrize("code", ["en", "es", "fr", "pt_BR", "tr", "ur"])
def test_no_button_of_the_editor_is_squeezed_or_cut(frame: Any, code: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(i18n, "_translation", i18n._translation)      # put back after
    i18n.load(code)
    d = gui_scripts.ScriptDialog(frame, "")
    try:
        d.Layout()
        inside = d.GetClientSize()
        buttons = [w for w in d.GetChildren() if isinstance(w, wx.Button)]
        assert len(buttons) == 7
        for b in buttons:
            rect, best = b.GetRect(), b.GetBestSize()
            assert rect.width >= best.width and rect.height >= best.height, (code, b.GetLabel(), rect, best)
            assert rect.right < inside.width and rect.bottom < inside.height, (code, b.GetLabel(), rect, inside)
        assert d.text.GetSize().height > inside.height // 2          # the row leaves the text its room
    finally:
        d.Destroy()


def test_the_keyboard_shortcuts_text_names_the_search_keys() -> None:
    editor_keys = main.SHORTCUTS.partition("Script editor")[2]
    assert "Ctrl+F" in editor_keys and "F3, Shift+F3" in editor_keys


def test_altgr_f_is_left_to_the_text(editor: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    box = Entry("farm")
    monkeypatch.setattr(wx, "TextEntryDialog", box)
    key(editor, ord("F"), ctrl=True, alt=True)
    assert box.asked == []
