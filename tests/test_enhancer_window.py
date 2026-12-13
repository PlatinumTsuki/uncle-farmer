"""Equipment Enhancer offers only eligible gear from the bag scan."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from unclefarmer import settings

wx = pytest.importorskip("wx")


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    try:
        window = wx.Frame(None)
    except Exception as exc:
        pytest.skip(f"no windows here: {exc}")
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


def test_enhancer_lists_bag_gear_and_keeps_only_eligible_selections(frame: Any) -> None:
    from unclefarmer.gui.crafting import EnhancerDialog

    profile = settings.load_profile("Hero")
    profile["scan"] = {
        "gear": ["Equipped Belt", "Sword"],
        "bag_gear": [{"name": "Sword", "enhanced": 12}, {"name": "Sword", "enhanced": 4},
                     {"name": "Sniper Bracers", "enhanced": 0}, {"name": "Iron Ring", "enhanced": None},
                     {"name": "Maxed Boots", "enhanced": 12}, {"name": ""},
                     {"name": "lzs0lzs2243lzs1lzsdiamond wedding ring"}, {"name": "Attack Medal"}],
    }
    profile["enhancer"] = {"items": ["Equipped Belt", "Sword", "Gear No Longer Owned", "Maxed Boots"]}
    settings.save_profile("Hero", profile)
    with EnhancerDialog(frame, "Hero") as dialog:
        assert list(dialog.items.GetStrings()) == ["Iron Ring", "Sniper Bracers", "Sword"]
        assert [dialog.items.IsChecked(i) for i in range(3)] == [False, False, True]
        assert dialog.collect()
        assert dialog.cfg["items"] == ["Sword"]


@pytest.mark.parametrize("bag_gear", [None, []])
def test_enhancer_does_not_offer_worn_or_saved_gear_without_bag_candidates(
    frame: Any, bag_gear: list[str] | None,
) -> None:
    from unclefarmer.gui.crafting import EnhancerDialog

    profile = settings.load_profile("Hero")
    profile["scan"] = {"gear": ["Equipped Belt"]}
    if bag_gear is not None:
        profile["scan"]["bag_gear"] = bag_gear
    profile["enhancer"] = {"items": ["Equipped Belt"]}
    settings.save_profile("Hero", profile)
    with EnhancerDialog(frame, "Hero") as dialog:
        assert dialog.items.GetCount() == 0
