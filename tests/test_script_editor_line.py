# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""Check (F5) in the script editor puts the cursor on the line in error, in every language: the number
comes from the error itself, not from its translated sentence ("{n}. satır: {msg}" in Turkish)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from unclefarmer import i18n  # noqa: E402
from unclefarmer.engine import script  # noqa: E402
from unclefarmer.gui import scripts as gui_scripts  # noqa: E402

LANGUAGES = [code for code, _name in i18n.languages()]
MISTAKES = [("say hi\n\nbogus\nsay bye\n", 3),                # an unknown command
            ("say a\nrepeat\n  say b\n", 2),                  # a block never ended: where it opens
            ("say hi\nset total = 1\nsay {other}\n", 3),      # found once the whole script is read
            ("repeat\n  wait: a moment\nend\n", 2),           # colons in the sentence itself
            ("\ufeffbogus\n", 1)]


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
    """What the editor's boxes say; a question is answered No."""
    shown: list[str] = []
    monkeypatch.setattr(gui_scripts, "error", lambda _parent, text: shown.append(text))
    monkeypatch.setattr(gui_scripts, "info", lambda _parent, text: shown.append(text))
    monkeypatch.setattr(gui_scripts, "ask", lambda _parent, text: shown.append(text) or False)
    return shown


@pytest.fixture
def language(request: pytest.FixtureRequest) -> Iterator[str]:
    i18n.load(request.param)
    yield request.param
    i18n.load("en")


def line_of_cursor(d: Any) -> int:
    ok, _column, row = d.text.PositionToXY(d.text.GetInsertionPoint())
    assert ok
    return row + 1


def test_the_languages_tried_include_turkish() -> None:
    assert "tr" in LANGUAGES and "en" in LANGUAGES


@pytest.mark.parametrize("language", LANGUAGES, indirect=True)
def test_check_puts_the_cursor_on_the_line_in_error(frame: Any, said: list[str], language: str) -> None:
    d = gui_scripts.ScriptDialog(frame, "")
    try:
        for text, line in MISTAKES:
            d.text.SetValue(text)
            d.text.SetInsertionPoint(d.text.GetLastPosition())
            d.on_check(None)
            assert line_of_cursor(d) == line, (language, text, said[-1])
            assert said[-1] == script.check(d.text.GetValue())        # the box says the whole sentence
    finally:
        d.Destroy()
    assert len(said) == len(MISTAKES)


def test_a_script_that_reads_correctly_leaves_the_cursor(frame: Any, said: list[str]) -> None:
    d = gui_scripts.ScriptDialog(frame, "")
    try:
        d.text.SetValue("say a\nsay b\n")
        d.text.SetInsertionPoint(2)
        d.on_check(None)
        assert d.text.GetInsertionPoint() == 2 and said == ["The script reads correctly."]
    finally:
        d.Destroy()


@pytest.mark.parametrize("line", [0, -1, 99])
def test_a_line_the_text_has_not_got_leaves_the_cursor(frame: Any, line: int) -> None:
    d = gui_scripts.ScriptDialog(frame, "")
    try:
        d.text.SetValue("say a\nsay b\n")
        d.text.SetInsertionPoint(2)
        d.go_to_line(line)
        assert d.text.GetInsertionPoint() == 2
    finally:
        d.Destroy()


def test_saving_a_script_with_a_mistake_asks_with_the_whole_sentence(frame: Any, said: list[str]) -> None:
    d = gui_scripts.ScriptDialog(frame, "")
    try:
        d.name.SetValue("Errands")
        d.text.SetValue("say a\nbogus\n")
        assert not d.on_save(None)
    finally:
        d.Destroy()
    assert said == ["The script has a mistake:\nline 2: unknown command: bogus\n\nSave it anyway?"]


def test_the_error_holds_its_line_and_check_still_gives_the_sentence() -> None:
    e = script.mistake("say a\nbogus\n")
    assert e is not None and e.line == 2 and str(e) == script.check("say a\nbogus\n")
    assert script.mistake("say a\n") is None and script.check("say a\n") is None
