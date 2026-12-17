# pyright: reportPrivateUsage=false
"""Equipment Enhancer offers only gear in the bag from the bag scan, and says what it left out."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from conftest import as_bot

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


def piece(name: str, level: int | None = 0, quality: int | None = 1) -> dict[str, Any]:
    return {"name": name, "enhanced": level, "quality": quality}


def test_enhancer_lists_bag_gear_and_keeps_saved_choices_in_view(frame: Any) -> None:
    from unclefarmer.gui.crafting import EnhancerDialog

    profile = settings.load_profile("Hero")
    profile["scan"] = {
        "gear": ["Equipped Belt", "Sword"],
        "bag_gear": [piece("Sword", 12), piece("Sword", 4), piece("Sniper Bracers"), piece("Iron Ring", None, None),
                     piece("Maxed Boots", 12), {"name": ""}, {"name": "lzs0lzs2243lzs1lzsdiamond wedding ring"},
                     {"name": "Attack Medal"}, {"enhanced": 3}, "junk"],
    }
    profile["enhancer"] = {"items": ["Equipped Belt", "Sword", "Gear No Longer Owned", "Maxed Boots"]}
    settings.save_profile("Hero", profile)
    with EnhancerDialog(frame, "Hero") as dialog:
        shown = list(dialog.items.GetStrings())
        assert dialog.gear == ["Iron Ring", "Sniper Bracers", "Sword", "Equipped Belt", "Gear No Longer Owned",
                               "Maxed Boots"]
        assert shown[:2] == ["Iron Ring", "Sniper Bracers"]
        assert "differ" in shown[2] and shown[2].startswith("Sword")
        assert all("chosen before" in label for label in shown[3:])
        assert [dialog.items.IsChecked(i) for i in range(6)] == [False, False, True, True, True, True]
        assert "chosen before" in dialog.note.GetValue()
        dialog.items.Check(4, False)                       # the player forgets one
        assert dialog.collect()
        assert dialog.cfg["items"] == ["Sword", "Equipped Belt", "Maxed Boots"]


def test_alike_pieces_of_one_name_are_one_plain_line(frame: Any) -> None:
    from unclefarmer.gui.crafting import EnhancerDialog

    profile = settings.load_profile("Hero")
    profile["scan"] = {"bag_gear": [piece("Sword", 4, 2), piece("Sword", 4, 2), piece("Shield", 3, 1),
                                    piece("Shield", 3, 2), piece("Axe", 12), piece("Axe", 12)]}
    settings.save_profile("Hero", profile)
    with EnhancerDialog(frame, "Hero") as dialog:
        shown = list(dialog.items.GetStrings())
        assert dialog.gear == ["Shield", "Sword"]
        assert shown[1] == "Sword" and "differ" in shown[0]


@pytest.mark.parametrize("scan", [{}, {"gear": ["Equipped Belt"]}, {"bag_gear": None}, {"bag_gear": "x"}])
def test_enhancer_without_a_bag_scan_says_so(frame: Any, scan: dict[str, Any]) -> None:
    from unclefarmer.gui.crafting import EnhancerDialog

    profile = settings.load_profile("Hero")
    profile["scan"] = scan
    profile["enhancer"] = {"items": []}
    settings.save_profile("Hero", profile)
    with EnhancerDialog(frame, "Hero") as dialog:
        assert dialog.items.GetCount() == 0
        assert "no scan" in dialog.note.GetValue() and "Scan it" in dialog.note.GetValue()


def test_enhancer_with_nothing_to_offer_says_why_and_never_offers_worn_gear(frame: Any) -> None:
    from unclefarmer.gui.crafting import EnhancerDialog

    profile = settings.load_profile("Hero")
    profile["scan"] = {"gear": ["Equipped Belt"], "bag_gear": []}
    profile["enhancer"] = {"items": []}
    settings.save_profile("Hero", profile)
    with EnhancerDialog(frame, "Hero") as dialog:
        assert dialog.items.GetCount() == 0
        assert "no piece in the bag" in dialog.note.GetValue() and "take it off" in dialog.note.GetValue()
        assert dialog.collect()
        assert dialog.cfg["items"] == []


def test_the_list_and_the_enhancer_point_at_the_same_pieces(frame: Any) -> None:
    from test_scan import FakeLink, hunter_answers
    from unclefarmer import scan
    from unclefarmer.engine import crafting
    from unclefarmer.gui.crafting import EnhancerDialog

    def row(uid: int, name: str, state: int, level: int = 0) -> dict[str, Any]:
        return {"uid": uid, "name": name, "equipped": state, "enhanced": level, "quality": 1}

    gear = [row(1, "Belt", 1, 9), row(2, "Belt", 0), row(3, "Ring", -1), row(4, "Boots", 1, 8),
            row(5, "Cloak", 0), row(6, "Cloak", 0), row(7, "Axe", 0), row(8, "Axe", 0, 4)]
    answers = hunter_answers()
    answers["mem equipment"] = gear
    profile = settings.load_profile("Hero")
    profile["scan"] = scan.scan(FakeLink(answers))
    profile["enhancer"] = {"items": []}
    settings.save_profile("Hero", profile)

    class Link:
        @staticmethod
        def json(line: str) -> list[dict[str, Any]]:
            return gear

    class Said:
        def __init__(self) -> None:
            self.lines: list[str] = []
            self.a = Link()

        def log(self, line: str, speak: bool = False) -> None:
            self.lines.append(line)

    with EnhancerDialog(frame, "Hero") as dialog:
        names = ("Belt", "Ring", "Boots", "Cloak", "Axe")
        taken = {name: crafting._piece_uids(as_bot(Said()), name) for name in names}
        assert dialog.gear == ["Axe", "Belt", "Cloak"]               # worn, broken and never-in-the-bag pieces are not offered
        assert taken == {"Belt": [2], "Ring": None, "Boots": None, "Cloak": [5, 6], "Axe": None}
        assert "differ" in dialog.items.GetString(0)                # the one the enhancer would refuse is marked


def test_a_saved_name_spelled_with_other_spaces_or_capitals_is_the_offered_piece(frame: Any) -> None:
    from unclefarmer.gui.crafting import EnhancerDialog

    profile = settings.load_profile("Hero")
    profile["scan"] = {"bag_gear": [piece("Wildfire Armor")]}
    profile["enhancer"] = {"items": ["wildfire  armor", "Wildfire Armor", "Old  Shield", "old shield"]}
    settings.save_profile("Hero", profile)
    with EnhancerDialog(frame, "Hero") as dialog:
        shown = list(dialog.items.GetStrings())
        assert shown[0] == "Wildfire Armor" and len(shown) == 2 and "chosen before" in shown[1]
        assert [dialog.items.IsChecked(i) for i in range(2)] == [True, True]
        assert dialog.collect()
        assert dialog.cfg["items"] == ["Wildfire Armor", "Old  Shield"]


@pytest.mark.parametrize("items", ["Wildfire Armor", None, 7, [None, 3]])
def test_a_hand_edited_list_of_saved_choices_does_not_fill_the_list_with_letters(frame: Any, items: Any) -> None:
    from unclefarmer.gui.crafting import EnhancerDialog

    profile = settings.load_profile("Hero")
    profile["scan"] = {"bag_gear": [piece("Wildfire Armor")]}
    profile["enhancer"] = {"items": items}
    settings.save_profile("Hero", profile)
    with EnhancerDialog(frame, "Hero") as dialog:
        assert list(dialog.items.GetStrings()) == ["Wildfire Armor"]
        assert dialog.collect()
        assert dialog.cfg["items"] == []
