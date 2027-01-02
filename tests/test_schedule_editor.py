"""Edit schedule: what the dialog shows for a schedule whose plan or character is gone or named in an older
way, and that Save never changes either without being asked."""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import schedule, settings
from unclefarmer.gui import schedules as gui_schedules

wx = pytest.importorskip("wx")

NOW = dt.datetime(2026, 11, 2, 5, 0)
HERO = settings.character_profile("Hero", 7, "S1")
HERO_S2 = settings.character_profile("Hero", 7, "S2")
BOB = settings.character_profile("Bob", 9, "S1")
ITEMS = [("plan", "Wolves"), ("script", "Caves")]


def stored(item: str = "plan:Wolves", who: str = HERO) -> schedule.Schedule:
    return {"id": "a1", "item": item, "character": who, "repeat": schedule.DAILY, "time": "06:00", "date": "",
            "days": [], "enabled": True}


def label(item: tuple[str, str]) -> str:
    return item[1]


class Open:
    """The dialog under test, in a frame that is destroyed afterwards."""

    def __init__(self, characters: list[str], s: schedule.Schedule | None, items: list[tuple[str, str]] = ITEMS) -> None:
        self.app = wx.GetApp() or wx.App(False)
        self.frame = wx.Frame(None)
        self.dialog = gui_schedules.EditScheduleDialog(self.frame, items, label, characters, lambda: NOW, s)

    def __enter__(self) -> Any:
        return self.dialog

    def __exit__(self, *_exc: object) -> None:
        self.dialog.Destroy()
        self.frame.Destroy()


def test_a_schedule_is_read_back_as_it_was_saved() -> None:
    with Open([BOB, HERO], stored("script:Caves", HERO)) as d:
        got = d.read()
        assert (got["item"], got["character"]) == ("script:Caves", HERO)


def test_a_plan_that_is_gone_stays_the_schedules_action_and_is_marked() -> None:
    with Open([HERO], stored("plan:Gone")) as d:
        assert d.read()["item"] == "plan:Gone"
        assert "no longer exists" in d.what.GetStringSelection() and "Gone" in d.what.GetStringSelection()
        assert d.what.GetCount() == len(ITEMS) + 1
        d.what.SetSelection(0)                            # the player chooses another one: it is that one
        assert d.read()["item"] == "plan:Wolves"


def test_a_character_that_is_gone_stays_the_schedules_character() -> None:
    with Open([BOB], stored(who=HERO)) as d:
        assert d.read()["character"] == HERO
        assert d.who.GetCount() == 2
        d.who.SetSelection(0)
        assert d.read()["character"] == BOB


def test_an_old_schedule_naming_its_character_plainly_gets_that_character() -> None:
    with Open([BOB, HERO], stored(who="Hero")) as d:
        assert d.read()["character"] == HERO
        assert d.who.GetCount() == 2                       # nothing added: it is one of the known ones
    with Open([BOB, HERO], stored(who="hero - S1")) as d:  # the label the list showed, in any case
        assert d.read()["character"] == HERO


def test_a_plain_name_two_characters_share_is_kept_as_written() -> None:
    with Open([BOB, HERO, HERO_S2], stored(who="Hero")) as d:
        assert d.read()["character"] == "Hero"
        assert d.who.GetStringSelection() == "Hero"


def test_a_plain_name_nobody_has_is_kept_as_written() -> None:
    with Open([BOB], stored(who="Hero")) as d:
        assert d.read()["character"] == "Hero"


def test_a_new_schedule_offers_the_first_character_and_no_missing_entries() -> None:
    with Open([BOB, HERO], None) as d:
        assert d.what.GetCount() == len(ITEMS) and d.who.GetCount() == 2
        assert d.read()["character"] == BOB


def test_with_no_known_character_save_says_so_instead_of_failing() -> None:
    with Open([], None) as d:
        with pytest.raises(ValueError, match="Choose a character"):
            d.read()


def test_skip_this_time_is_offered_only_while_one_waits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    clock = [NOW]
    sch = schedule.Scheduler(str(tmp_path / "schedules.json"))
    sch.add({**stored(), "time": "04:50"}, NOW - dt.timedelta(hours=1))        # due at 04:50, never looked at
    sch.add({**stored("script:Caves", BOB), "time": "13:00"}, NOW)
    said: list[str] = []
    window = gui_schedules.SchedulesDialog(frame, sch, ITEMS, label, [HERO, BOB], lambda: clock[0], said=said.append)
    try:
        assert window.list.GetItemCount() == 2 and window.skip_btn.IsEnabled()
        gui_schedules.select_row(window.list, 1)
        window.sync()
        assert not window.skip_btn.IsEnabled()                                  # 13:00 is still to come
        gui_schedules.select_row(window.list, 0)
        window.sync()
        assert window.skip() is True
        assert said == ["Wolves for %s: skipped (you skipped it this time)" % HERO]
        assert [h["outcome"] for h in sch.items[0]["history"]] == ["skipped"]
        assert not window.skip_btn.IsEnabled()
        said.clear()
        assert window.skip() is False and said == ["It isn't waiting any more."]
    finally:
        window.Destroy()
        frame.Destroy()


def test_the_skip_button_follows_the_clock_while_the_window_is_open(tmp_path: Path) -> None:
    _app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    clock = [NOW]
    sch = schedule.Scheduler(str(tmp_path / "schedules.json"))
    sch.add({**stored(), "time": "13:00"}, NOW)
    window = gui_schedules.SchedulesDialog(frame, sch, ITEMS, label, [HERO], lambda: clock[0])
    try:
        assert window.timer.IsRunning() and not window.skip_btn.IsEnabled()
        clock[0] = NOW.replace(hour=13, minute=1)           # its time came, the selection didn't move
        window.timer.Notify()
        assert window.skip_btn.IsEnabled()
        clock[0] = clock[0] + schedule.LATE                 # waited too long
        window.timer.Notify()
        assert not window.skip_btn.IsEnabled()
    finally:
        window.Destroy()
        assert not window.timer.IsRunning()
        frame.Destroy()


def test_a_skip_that_cannot_be_saved_is_told_in_a_box(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    sch = schedule.Scheduler(str(tmp_path / "schedules.json"))
    sch.add({**stored(), "time": "04:55"}, NOW - dt.timedelta(hours=1))
    said: list[str] = []
    errors: list[str] = []

    def box(_parent: object, text: str, *_a: object) -> None:
        errors.append(text)
    monkeypatch.setattr(gui_schedules, "error", box)
    window = gui_schedules.SchedulesDialog(frame, sch, ITEMS, label, [HERO], lambda: NOW, said=said.append)
    try:
        def fail(*_a: object) -> None:
            raise OSError("disk full")
        monkeypatch.setattr(schedule, "save", fail)
        assert window.skip() is False
        assert errors and "disk full" in errors[0] and said == []
        assert schedule.due_waiting(sch.items[0], NOW) is None                  # skipped all the same
    finally:
        window.Destroy()
        frame.Destroy()
