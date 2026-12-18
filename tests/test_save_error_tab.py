"""A refusal at saving takes the player to what it is about: the tab is selected and the focus is put
on the field before the message is read out. The message used to come with the window still on the tab
the player was on (and, for some, the focus left where it was), so a blind player did not know where
to go: only some of the messages said which tab."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from conftest import returning

from unclefarmer import settings

wx = pytest.importorskip("wx")

from unclefarmer.gui import common, plan as plan_gui, profile as gui, setup as setup_gui  # noqa: E402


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
    out: list[str] = []

    def error(_parent: object, message: str, title: str | None = None) -> None:
        out.append(message)
    for module in (gui, setup_gui, plan_gui):
        monkeypatch.setattr(module, "error", error)
    return out


@pytest.fixture
def focused(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    out: list[Any] = []

    def spy(self: Any) -> None:
        out.append(self)
    monkeypatch.setattr(wx.Window, "SetFocus", spy)
    return out


def notebook(d: Any) -> Any:
    return next(c for c in d.GetChildren() if isinstance(c, wx.Notebook))


def go_to(d: Any, title: str) -> None:
    nb = notebook(d)
    nb.SetSelection(next(i for i in range(nb.GetPageCount()) if nb.GetPageText(i) == title))


def tab(d: Any) -> str:
    nb = notebook(d)
    return nb.GetPageText(nb.GetSelection())


def character(frame: Any) -> Any:
    d = gui.ProfileDialog(frame, "Hero")
    d.EndModal = returning(None)                # type: ignore[method-assign]
    return d


def advanced(frame: Any) -> Any:
    d = gui.AdvancedDialog(frame, "Hero", settings.load_profile("Hero"))
    d.EndModal = returning(None)                # type: ignore[method-assign]
    return d


def test_the_character_window_goes_to_the_talents_when_they_are_not_known_yet(
        frame: Any, said: list[str], focused: list[Any]) -> None:
    d = character(frame)
    try:
        d.farm_talents.SetValue(True)
        go_to(d, "Overview")
        d.on_ok(wx.CommandEvent())
        assert len(said) == 1 and "talents" in said[0]
        assert tab(d) == "Talents" and focused[-1] is d.farm_talent_list
    finally:
        d.Destroy()


def test_the_character_window_goes_to_the_talents_list_that_has_nothing_ticked(
        frame: Any, said: list[str], focused: list[Any]) -> None:
    d = character(frame)
    try:
        d.talent_names = ["Fire", "Ice"]
        d.farm_talent_list.Set(d.talent_names)
        d.usual_talent_list.Set(d.talent_names)
        d.farm_talents.SetValue(True)
        go_to(d, "Fighting")
        d.on_ok(wx.CommandEvent())
        assert said and tab(d) == "Talents" and focused[-1] is d.farm_talent_list
        said.clear()
        d.farm_talent_list.Check(0, True)
        d.talents_back.SetValue(True)
        go_to(d, "Fighting")
        d.on_ok(wx.CommandEvent())
        assert said and tab(d) == "Talents" and focused[-1] is d.usual_talent_list
    finally:
        d.Destroy()


def test_the_character_window_goes_to_the_medals(frame: Any, said: list[str], focused: list[Any]) -> None:
    d = character(frame)
    try:
        d.farm_medals.SetValue(True)
        go_to(d, "Potions")
        d.on_ok(wx.CommandEvent())
        assert said and tab(d) == "Medals" and focused[-1] is d.farm_medal_list
    finally:
        d.Destroy()


@pytest.mark.parametrize("what,field", [("create", "name"), ("hand_over", "hand_to"), ("hunt", "hunt_message")])
def test_the_character_window_goes_to_the_team_tab_field_that_lacks_what_it_needs(
        frame: Any, said: list[str], focused: list[Any], what: str, field: str) -> None:
    d = character(frame)
    try:
        for other in ("create", "remake", "accept", "hand_over", "hunt"):
            d.team_ui[other].SetValue(False)
        d.team_ui[what].SetValue(True)
        d.team_ui["name"].SetValue("")
        d.team_ui["hand_to"].SetValue("")
        d.team_ui["hunt_message"].SetValue("")
        go_to(d, "Fighting")
        d.on_ok(wx.CommandEvent())
        assert said and said[0].startswith("Team tab:")
        assert tab(d) == "Team" and focused[-1] is d.team_ui[field]
    finally:
        d.Destroy()


def test_a_character_that_saves_fine_does_not_move_the_player(frame: Any, said: list[str],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    d = character(frame)
    try:
        monkeypatch.setattr(gui, "save_file", returning(True))
        go_to(d, "Bosses")
        d.on_ok(wx.CommandEvent())
        assert said == [] and tab(d) == "Bosses"
    finally:
        d.Destroy()


def test_advanced_goes_to_the_keys_for_a_key_the_bot_cannot_press(frame: Any, said: list[str],
                                                                  focused: list[Any]) -> None:
    d = advanced(frame)
    try:
        d.keys[gui.KEYS[0][0]] = "banana"
        go_to(d, "Fighting")
        d.on_ok(wx.CommandEvent())
        assert said and "banana" in said[0]
        assert tab(d) == "Keys" and focused[-1] is d.key_list
    finally:
        d.Destroy()


def test_advanced_goes_to_the_attack_keys_and_to_the_hearthstone(frame: Any, said: list[str],
                                                                 focused: list[Any]) -> None:
    d = advanced(frame)
    try:
        d.attack_keys.SetValue("")
        go_to(d, "Other")
        d.on_ok(wx.CommandEvent())
        assert said and tab(d) == "Keys" and focused[-1] is d.attack_keys
        said.clear()
        d.attack_keys.SetValue("j")
        d.keys["hearthstone_key"] = ""
        d.hearth_item.SetValue("")
        go_to(d, "Skills")
        d.on_ok(wx.CommandEvent())
        assert said and tab(d) == "Other" and focused[-1] is d.hearth_item
    finally:
        d.Destroy()


def test_advanced_goes_to_the_number_that_is_not_one(frame: Any, said: list[str], focused: list[Any]) -> None:
    d = advanced(frame)
    try:
        d.attack_gap.SetValue("soon")
        go_to(d, "Keys")
        d.on_ok(wx.CommandEvent())
        assert said and tab(d) == "Fighting" and focused[-1] is d.attack_gap
    finally:
        d.Destroy()


def test_the_settings_window_goes_to_the_daily_stop_time(frame: Any, said: list[str], focused: list[Any]) -> None:
    d = setup_gui.SetupDialog(frame, {})
    try:
        d.day_on.SetValue(True)
        d.day_at.SetValue("99:99")
        go_to(d, "Speech and language")
        assert d.valid() is False
        assert said and tab(d) == "Farming day" and focused[-1] is d.day_at
    finally:
        d.Destroy()


def test_a_farming_spot_goes_to_the_field_that_cannot_be_read(frame: Any, said: list[str],
                                                              focused: list[Any]) -> None:
    d = plan_gui.StepDialog(frame, {}, returning({}))
    try:
        d.points.SetValue("not cells")
        go_to(d, "Monsters")
        d.on_ok(wx.CommandEvent())
        assert said and tab(d) == "Farming" and focused[-1] is d.points
    finally:
        d.Destroy()


# ---------------------------------------------------------------- the helper, in the cases around the normal one
def test_a_control_in_a_tab_inside_a_tab_brings_both_tabs(frame: Any, focused: list[Any]) -> None:
    outer = wx.Notebook(frame)
    first, second = wx.Panel(outer), wx.Panel(outer)
    outer.AddPage(first, "First")
    outer.AddPage(second, "Second")
    inner = wx.Notebook(second)
    left, right = wx.Panel(inner), wx.Panel(inner)
    inner.AddPage(left, "Left")
    inner.AddPage(right, "Right")
    box = wx.TextCtrl(right)
    common.show_control(box)
    assert outer.GetSelection() == 1 and inner.GetSelection() == 1 and focused == [box]


def test_a_control_in_a_window_without_tabs_only_gets_the_focus(frame: Any, focused: list[Any]) -> None:
    box = wx.TextCtrl(frame)
    common.show_control(box)
    assert focused == [box]


@pytest.mark.parametrize("nothing", [None, "a name", 7])
def test_something_that_is_not_a_control_is_left_alone(focused: list[Any], nothing: object) -> None:
    common.show_control(nothing)
    assert focused == []


def test_a_control_that_is_gone_is_left_alone(frame: Any) -> None:
    box = wx.TextCtrl(frame)
    box.Destroy()
    common.show_control(box)
