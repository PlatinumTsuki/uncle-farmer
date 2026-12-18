"""Autopilot: saving with "Farm with: a plan" and no plan to choose puts the focus on the plan list
before the refusal is read out (the window may be on another tab, such as Before farming)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from unclefarmer.engine import autopilot as engine  # noqa: E402
from unclefarmer.gui import autopilot as gui  # noqa: E402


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


@pytest.mark.parametrize("by", ["gather", "done"])
def test_no_plan_to_farm_with_takes_the_player_to_the_plan_list(
        monkeypatch: pytest.MonkeyPatch, frame: Any, by: str) -> None:
    order: list[str] = []
    def said(_parent: Any, _message: Any, _title: Any = None) -> None:
        order.append("said")

    def focused(_self: Any) -> None:
        order.append("focus")

    monkeypatch.setattr(gui, "error", said)
    monkeypatch.setattr(wx.Window, "SetFocus", focused)
    with gui.AutopilotDialog(frame, "Hero", [], None) as d:
        d.farm.SetSelection(engine.FARMS.index("plan"))
        if by == "gather":
            assert d.gather() is None
        else:
            d.done(wx.ID_OK)
        assert order == ["focus", "said"]
