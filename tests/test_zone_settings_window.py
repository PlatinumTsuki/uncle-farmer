"""Advanced settings, Fighting, "Danger zones and Polson Wetland": the box for farming inside the
danger zones (off by default) and the two fusion power lines. Polson Wetland uses the lines with or
without the box, so they can always be changed; on OK a go back line under 10 above the leave line is
raised, and a message box says so."""

# pyright: reportPrivateUsage=false
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from conftest import returning  # noqa: E402
from unclefarmer import settings  # noqa: E402
from unclefarmer.engine import profilecopy, zonefarm  # noqa: E402
from unclefarmer.gui import profile as gui  # noqa: E402
from unclefarmer.gui.common import field_label  # noqa: E402

KEYS = ("hazard_farm", "hazard_exit_power", "hazard_back_power")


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
    """What the window's message boxes were told."""
    out: list[str] = []

    def note(_parent: object, message: str, _title: str | None = None) -> None:
        out.append(message)
    monkeypatch.setattr(gui, "info", note)
    monkeypatch.setattr(gui, "error", note)
    return out


def click(box: Any, value: bool) -> None:
    """Tick or untick a box as the player does: its value, then its event."""
    box.SetValue(value)
    evt = wx.CommandEvent(wx.wxEVT_CHECKBOX, box.GetId())
    evt.SetEventObject(box)
    evt.SetInt(int(value))
    box.GetEventHandler().ProcessEvent(evt)


def advanced(frame: Any, **values: Any) -> tuple[Any, dict[str, Any]]:
    p = settings.load_profile("Hero")
    p.update(values)
    d = gui.AdvancedDialog(frame, "Hero", p)
    d.EndModal = returning(None)                # type: ignore[method-assign]
    return d, p


def usable(ctrl: Any) -> tuple[bool, bool]:
    """(the field, its label): both greyed out or both usable, as a screen reader reads them."""
    label = field_label(ctrl)
    assert label is not None
    return ctrl.IsEnabled(), label.IsEnabled()


def test_the_box_and_the_lines_are_on_advanced_fighting_off_by_default(frame: Any) -> None:
    d, _p = advanced(frame)
    try:
        text = d.hazard_farm.GetLabel()
        assert text.startswith("Farm inside poison, lava and fire &zones when protected")
        assert "Swift" in text and "Poison Immunity" in text and "fusion beast" in text
        # the group's name, which NVDA reads on entering it
        assert d.hazard_farm.GetParent().GetLabel() == "Danger zones and Polson Wetland"
        assert not d.hazard_farm.GetValue()
        assert (d.hazard_exit.GetValue(), d.hazard_back.GetValue()) == (10, 100)
        assert (d.hazard_exit.GetMin(), d.hazard_exit.GetMax()) == (6, 90)
        assert (d.hazard_back.GetMin(), d.hazard_back.GetMax()) == (20, 100)
        assert d.hazard_exit.GetName() == ("Leave a zone when fusion power drops to "      # what NVDA reads
                                           "(under 10, at your own risk)")
        assert d.hazard_back.GetName() == "Go back into a zone when fusion power is back to"
        assert usable(d.hazard_exit) == usable(d.hazard_back) == (True, True)
    finally:
        d.Destroy()


def test_the_leave_line_says_under_10_is_at_your_own_risk(frame: Any) -> None:
    """The field still takes 6 to 9: the label, read on it, only says what that means."""
    d, p = advanced(frame, hazard_exit_power=6)
    try:
        label = field_label(d.hazard_exit)
        assert label is not None
        assert label.GetLabel() == "Leave a zone when fusion power drops to (under 10, at your own risk):"
        assert d.hazard_exit.GetValue() == 6
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    assert p["hazard_exit_power"] == 6


def test_the_lines_stay_usable_for_polson_wetland_without_the_box(frame: Any, said: list[str]) -> None:
    """Tab reaches the lines with the box ticked or not, and what is typed there is kept."""
    d, _p = advanced(frame)
    try:
        for ticked in (True, False):
            click(d.hazard_farm, ticked)
            assert usable(d.hazard_exit) == usable(d.hazard_back) == (True, True)
    finally:
        d.Destroy()
    d, p = advanced(frame)                      # never ticked
    try:
        assert usable(d.hazard_exit) == usable(d.hazard_back) == (True, True)
        d.hazard_exit.SetValue(25)
        d.hazard_back.SetValue(70)
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    assert said == []
    assert [p[k] for k in KEYS] == [False, 25, 70]


@pytest.mark.parametrize("leave, back, shown", [
    (500, 500, (90, 100)),
    (-3, -3, (6, 20)),
    ("abc", None, (10, 100)),          # no number: the defaults
    (True, 60.0, (10, 60)),
])
def test_the_window_shows_the_lines_within_their_bounds(frame: Any, leave: Any, back: Any,
                                                        shown: tuple[int, int]) -> None:
    d, _p = advanced(frame, hazard_exit_power=leave, hazard_back_power=back)
    try:
        assert (d.hazard_exit.GetValue(), d.hazard_back.GetValue()) == shown
    finally:
        d.Destroy()


@pytest.mark.parametrize("leave, back", [(20, 30), (6, 20), (90, 100)])
def test_ok_keeps_lines_at_least_10_apart_without_a_word(frame: Any, said: list[str], leave: int,
                                                         back: int) -> None:
    d, p = advanced(frame)
    try:
        click(d.hazard_farm, True)
        d.hazard_exit.SetValue(leave)
        d.hazard_back.SetValue(back)
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    assert said == []
    assert [p[k] for k in KEYS] == [True, leave, back]


@pytest.mark.parametrize("leave, back, raised", [(50, 55, 60), (15, 20, 25), (90, 20, 100)])
def test_ok_raises_a_go_back_line_too_close_to_the_leave_line_and_says_so(
        frame: Any, said: list[str], leave: int, back: int, raised: int) -> None:
    d, p = advanced(frame, hazard_farm=True)
    try:
        d.hazard_exit.SetValue(leave)
        d.hazard_back.SetValue(back)
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    assert said == ["Go back value raised to %d: it must be at least 10 above the leave value" % raised]
    assert [p[k] for k in KEYS] == [True, leave, raised]


def test_the_lines_are_kept_and_checked_while_the_box_is_unticked(frame: Any, said: list[str]) -> None:
    """Polson Wetland farms with these lines too, with or without the box."""
    d, p = advanced(frame, hazard_exit_power=40, hazard_back_power=20)     # a hand-edited profile
    try:
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    assert [p[k] for k in KEYS] == [False, 40, 50] and len(said) == 1

    d, p = advanced(frame)                  # ticked, set, unticked again: the lines stay
    try:
        click(d.hazard_farm, True)
        d.hazard_exit.SetValue(25)
        d.hazard_back.SetValue(70)
        click(d.hazard_farm, False)
        assert usable(d.hazard_exit) == usable(d.hazard_back) == (True, True)
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    assert [p[k] for k in KEYS] == [False, 25, 70]


def test_the_character_window_saves_what_advanced_set(frame: Any, said: list[str]) -> None:
    d = gui.ProfileDialog(frame, "Hero")
    d.EndModal = returning(None)                # type: ignore[method-assign]
    try:
        inner = gui.AdvancedDialog(d, "Hero", d.p)
        inner.EndModal = returning(None)        # type: ignore[method-assign]
        try:
            click(inner.hazard_farm, True)
            inner.hazard_exit.SetValue(30)
            inner.hazard_back.SetValue(80)
            inner.on_ok(wx.CommandEvent())
        finally:
            inner.Destroy()
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    again = settings.load_profile("Hero")
    assert [again[k] for k in KEYS] == [True, 30, 80]
    assert said == []


def test_reset_the_fighting_settings_leaves_the_zone_choices(frame: Any, said: list[str],
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gui, "ask", returning(True))
    d, p = advanced(frame, hazard_farm=True, hazard_exit_power=30, hazard_back_power=80)
    try:
        d.on_reset_fighting()
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    assert [p[k] for k in KEYS] == [True, 30, 80]


def test_copying_from_another_character_leaves_the_zone_choices() -> None:
    assert not set(KEYS) & set(profilecopy.FIGHTING_KEYS)
    theirs = dict(settings.PROFILE_DEFAULTS, hazard_farm=True, hazard_exit_power=30)
    assert not set(KEYS) & set(profilecopy.fighting(theirs, with_skills=True))


def test_an_export_carries_the_zone_choices_to_another_character(tmp_path: Path) -> None:
    p = settings.load_profile("Hero")
    p.update(hazard_farm=True, hazard_exit_power=30, hazard_back_power=80)
    settings.save_profile("Hero", p)
    path = str(tmp_path / "hero.unclefarmer-profile.json")
    settings.export_profile("Hero", path)
    _source, imported = settings.read_profile_export(path)
    settings.import_profile("Bob", imported)
    again = settings.load_profile("Bob")
    assert [again[k] for k in KEYS] == [True, 30, 80]


@pytest.mark.parametrize("profile, own", [
    ({}, (10, 100)),
    ({"hazard_exit_power": 50, "hazard_back_power": 40}, (50, 40)),     # the raise is lines()'s
    ({"hazard_exit_power": 95, "hazard_back_power": 5}, (90, 20)),
])
def test_each_line_alone_is_kept_in_its_bounds(profile: dict[str, Any], own: tuple[int, int]) -> None:
    assert zonefarm.own_lines(profile) == own
