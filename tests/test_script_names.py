"""A script is found by the name the Plans tab lists it under: a file placed by hand keeps its own name, the
script of the day (named from a character with a dot or a long dash in it) is found by its file name."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from unclefarmer import paths, schedule
from unclefarmer.engine import plan, resume
from unclefarmer.gui.mainparts.base import saved_item

wx = pytest.importorskip("wx")


@pytest.fixture
def scripts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(paths, "SCRIPTS", str(tmp_path))
    (tmp_path / "Dr_ Bob - day.mwf").write_text("x", encoding="utf-8")
    (tmp_path / "ma.v2.mwf").write_text("x", encoding="utf-8")
    return tmp_path


def test_a_name_with_a_dot_is_turned_into_the_file_name(scripts: Path) -> None:
    assert saved_item("script:Dr. Bob - day") == ("script", "Dr_ Bob - day")
    assert plan.script_path("Dr. Bob - day") == str(scripts / "Dr_ Bob - day.mwf")
    assert resume.item_of({"item": "script:Dr. Bob - day"}) == ("script", "Dr_ Bob - day")
    assert schedule.item_of({"item": "script:Dr. Bob - day"}) == ("script", "Dr_ Bob - day")


def test_a_file_placed_by_hand_keeps_its_own_name(scripts: Path) -> None:
    assert [n for n in plan.script_names() if "v2" in n] == ["ma.v2"]
    assert saved_item("script:ma.v2") == ("script", "ma.v2")
    assert resume.item_of({"item": "script:ma.v2"}) == ("script", "ma.v2")
    assert schedule.item_of({"item": "script:ma.v2"}) == ("script", "ma.v2")
    assert plan.script_path("ma.v2") == str(scripts / "ma.v2.mwf")


def test_a_script_that_is_not_there_and_a_plan_are_left_as_they_are(scripts: Path) -> None:
    assert saved_item("script:Gone. one") == ("script", "Gone_ one")
    assert saved_item("plan:Dr. Bob") == ("plan", "Dr. Bob")
    assert saved_item("script:") == ("script", "")


def test_a_missing_scripts_folder_gives_the_file_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "SCRIPTS", str(tmp_path / "nowhere"))
    assert paths.script_name("a.b") == "a_b"


def test_the_edit_window_finds_the_script_of_the_day(scripts: Path) -> None:
    from unclefarmer.gui import schedules as gui_schedules
    app = wx.GetApp() or wx.App(False)
    assert app
    frame = wx.Frame(None)
    items = [("plan", "Wolves"), ("script", "Dr_ Bob - day")]
    row: schedule.Schedule = {"id": "a1", "item": "script:Dr. Bob - day", "character": "Hero", "repeat": schedule.DAILY,
                              "time": "06:00", "date": "", "days": [], "enabled": True}
    dialog = gui_schedules.EditScheduleDialog(frame, items, lambda i: i[1], ["Hero"], lambda: dt.datetime(2026, 11, 2, 5, 0), row)
    try:
        assert dialog.what.GetCount() == 2
        assert "no longer exists" not in dialog.what.GetStringSelection()
        assert dialog.read()["item"] == "script:Dr_ Bob - day"
    finally:
        dialog.Destroy()
        frame.Destroy()
