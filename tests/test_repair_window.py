"""Character settings, Fighting: with no repair chosen the stop for broken gear has no effect, so its
box is greyed; what it was set to is kept."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from conftest import returning

from unclefarmer import settings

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


def choose(choice: Any, index: int) -> None:
    """Pick from a list as the player does: its selection, then its event."""
    choice.SetSelection(index)
    evt = wx.CommandEvent(wx.wxEVT_CHOICE, choice.GetId())
    evt.SetEventObject(choice)
    evt.SetInt(index)
    choice.GetEventHandler().ProcessEvent(evt)


@pytest.mark.parametrize("ticked", [True, False])
def test_the_gear_stop_is_greyed_with_no_repair_and_keeps_its_value(frame: Any, ticked: bool) -> None:
    from unclefarmer.gui.profile import ProfileDialog
    p = settings.load_profile("Hero")
    p.update(repair_with="off", stop_when_gear_broken=ticked)
    settings.save_profile("Hero", p)
    d = ProfileDialog(frame, "Hero")
    try:
        assert not d.gear_stop.IsEnabled() and d.gear_stop.GetValue() is ticked
        choose(d.repair, 0)
        assert d.gear_stop.IsEnabled()
        choose(d.repair, 1)
        assert d.gear_stop.IsEnabled()
        choose(d.repair, 2)
        assert not d.gear_stop.IsEnabled() and d.gear_stop.GetValue() is ticked
        d.EndModal = returning(None)            # type: ignore[method-assign]
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    saved = settings.load_profile("Hero")
    assert saved["repair_with"] == "off" and saved["stop_when_gear_broken"] is ticked
