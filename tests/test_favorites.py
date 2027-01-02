"""Run, Start favorite 1 to 3: a plan or script kept in the settings, set from the Plans list's menu,
started like Start on the selected game, following a rename."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import settings, shortcuts
from unclefarmer.engine import plan as plans

wx = pytest.importorskip("wx")

WOLVES, CAVES = ("plan", "Wolves"), ("script", "Caves")


@pytest.fixture
def window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    from alt_letters import ASSERTION, close_main_window, open_main_window
    app = wx.GetApp() or wx.App(False)
    try:
        frame = open_main_window(monkeypatch, tmp_path)
    except ASSERTION as e:
        pytest.skip("no windows here: %s" % e)
    frame.items = [WOLVES, CAVES]
    frame.what.Set(["Wolves", "Caves (script)"])
    frame.what.SetSelection(0)
    frame.plan_list.Set(["Wolves", "Caves (script)"])
    frame.said, frame.begun = [], []

    def say(text: str, *_a: object, **_k: object) -> None:
        frame.said.append(text)

    def start(pid: int | None = None, item: tuple[str, str] | None = None) -> None:
        frame.begun.append(item)

    def selected_pid() -> int:
        return 5
    monkeypatch.setattr(frame, "say", say)
    monkeypatch.setattr(frame, "start", start)
    monkeypatch.setattr(frame, "selected_pid", selected_pid)
    yield frame
    close_main_window(frame)
    app.ProcessPendingEvents()


def set_favorite(frame: Any, item: tuple[str, str], slot: int) -> None:
    frame.plan_list.SetSelection(frame.items.index(item))
    frame.set_favorite(slot)


def label(frame: Any, slot: int) -> str:
    return frame.action_items["run_favorite%d" % slot].GetItemLabel()


def test_no_key_is_given_and_they_work_with_a_window_open() -> None:
    for slot in (1, 2, 3):
        action = shortcuts.BY_ID["run_favorite%d" % slot]
        assert action.keys == "" and action.quiet     # as Start: nothing changes for who sets no key


def test_an_empty_favorite_says_so(window: Any) -> None:
    window.start_favorite(2)
    assert window.said == ["Favorite 2 is empty. Set it in the menu of the Plans list."] and window.begun == []


def test_a_set_favorite_is_kept_named_and_started(window: Any) -> None:
    set_favorite(window, CAVES, 1)
    assert settings.load_app()["favorites"] == {"1": "script:Caves"}
    assert window.said == ["Caves (script) is favorite 1."]
    assert label(window, 1) == "Start favorite &1: Caves" and label(window, 2) == "Start favorite &2"
    window.start_favorite(1)
    assert window.begun == [CAVES] and window.what.GetSelection() == 1


def test_a_name_with_an_ampersand_takes_no_letter_in_the_menu(window: Any) -> None:
    window.items = [("plan", "Boar & Wolf")]
    window.plan_list.Set(["Boar & Wolf"])
    set_favorite(window, ("plan", "Boar & Wolf"), 3)
    assert label(window, 3) == "Start favorite &3: Boar && Wolf"


def test_a_deleted_plan_is_said(window: Any) -> None:
    set_favorite(window, WOLVES, 1)
    window.items = [CAVES]
    window.said.clear()
    window.start_favorite(1)
    assert window.said == ["Favorite 1, Wolves, isn't there any more."] and window.begun == []


def test_a_name_in_another_case_is_the_same_file(window: Any) -> None:
    set_favorite(window, WOLVES, 1)
    window.items = [("plan", "wolves")]
    window.what.Set(["wolves"])
    window.start_favorite(1)
    assert window.begun == [("plan", "wolves")]


def test_a_renamed_plan_stays_the_favorite(window: Any) -> None:
    set_favorite(window, WOLVES, 1)
    set_favorite(window, WOLVES, 2)
    set_favorite(window, CAVES, 3)
    window.rename_favorites("plan", "Wolves", "Night")
    assert settings.load_app()["favorites"] == {"1": "plan:Night", "2": "plan:Night", "3": "script:Caves"}
    assert label(window, 1) == "Start favorite &1: Night"


def test_renaming_through_the_plan_windows_follows(window: Any) -> None:
    from unclefarmer.engine import uses
    set_favorite(window, WOLVES, 1)
    window.lost_after_rename(uses.PLAN, "Wolves", "Night", window.lost_found(uses.PLAN, "Wolves"))
    assert settings.load_app()["favorites"] == {"1": "plan:Night"}


def test_a_busy_game_is_said_and_keeps_the_choice(window: Any) -> None:
    set_favorite(window, CAVES, 1)
    window.said.clear()
    window.runs = {5: object()}
    window.start_favorite(1)
    assert window.said == ["Already running."] and window.begun == [] and window.what.GetSelection() == 0
    window.runs = {}


def test_a_script_that_names_its_character_starts_beside_a_busy_game(window: Any) -> None:
    with open(plans.script_path("Caves"), "w", encoding="utf-8") as f:
        f.write('login "Bob"\nwait 1\n')
    set_favorite(window, CAVES, 1)
    window.runs = {5: object()}
    window.start_favorite(1)
    assert window.begun == [CAVES]
    window.runs = {}


def test_the_run_menu_entry_and_its_key_reach_it(window: Any) -> None:
    set_favorite(window, WOLVES, 2)
    window.do_action("run_favorite2")
    assert window.begun == [WOLVES]
