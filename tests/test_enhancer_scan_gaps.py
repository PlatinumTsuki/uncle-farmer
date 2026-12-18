"""The Equipment Enhancer's list, from a saved scan: pieces of one name that a scan made before the
quality was kept can't be told apart, and the list says so."""
from __future__ import annotations

from typing import Any

from unclefarmer.gui import crafting as gui

DIFFER = "pieces of this name that differ"


def scan(*rows: dict[str, Any]) -> dict[str, Any]:
    return {"bag_gear": list(rows)}


def row(level: int | None, quality: int | None = None, name: str = "Wildfire Armor") -> dict[str, Any]:
    return {"name": name, "enhanced": level, "quality": quality}


def test_two_pieces_of_one_level_with_no_saved_quality_are_marked() -> None:
    offered, scanned = gui.bag_candidates(scan(row(3), row(3)))
    assert scanned and DIFFER in offered["Wildfire Armor"]
    assert gui.has_unclear(scan(row(3), row(3)))


def test_two_pieces_with_no_saved_level_are_marked() -> None:
    offered, _ = gui.bag_candidates(scan(row(None, 2), row(None, 2)))
    assert DIFFER in offered["Wildfire Armor"]


def test_one_piece_with_nothing_to_compare_is_not_marked() -> None:
    offered, _ = gui.bag_candidates(scan(row(3)))
    assert offered == {"Wildfire Armor": "Wildfire Armor"}
    assert not gui.has_unclear(scan(row(3)))


def test_two_pieces_that_are_known_and_alike_are_not_marked() -> None:
    offered, _ = gui.bag_candidates(scan(row(3, 2), row(3, 2)))
    assert offered == {"Wildfire Armor": "Wildfire Armor"}
    assert not gui.has_unclear(scan(row(3, 2), row(3, 2)))


def test_a_name_whose_pieces_all_reached_the_top_is_not_offered_nor_asked_about() -> None:
    top = [row(gui.MAX_ENHANCE), row(gui.MAX_ENHANCE)]
    assert gui.bag_candidates(scan(*top))[0] == {}
    assert not gui.has_unclear(scan(*top))


def test_no_list_in_the_scan_is_not_unclear() -> None:
    assert not gui.has_unclear({})
    assert gui.bag_candidates({}) == ({}, False)


def test_the_note_asks_for_a_new_scan_only_when_something_is_lacking() -> None:
    assert "scan again" in gui.enhancer_note(True, True, False, True)
    assert "can't be told apart" in gui.enhancer_note(True, True, False, True)
    assert "can't be told apart" not in gui.enhancer_note(True, True, False)
    assert "can't be told apart" not in gui.enhancer_note(False, False, False, True)
