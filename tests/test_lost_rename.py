# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""Renaming a plan or a script in its window: what names the old name follows the new one (the main window does it:
gui/mainparts/lostitems.py), told in the one box the rename always showed; without a main window the old behaviour
stays (it only tells, tests/test_rename_references.py)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from unclefarmer import schedule, settings  # noqa: E402
from unclefarmer.engine import chain, plan as plans  # noqa: E402
from unclefarmer.gui import plan as gui_plan, scripts as gui_scripts  # noqa: E402
from unclefarmer.gui.mainparts import lostitems  # noqa: E402

HERO = "Hero\x1fS1\x1f1"
NOW = dt.datetime(2026, 12, 22, 12, 0)


class MainStandIn(lostitems.LostItemsMixin):
    """The main window as far as a renaming window knows it."""

    def __init__(self, scheduler: schedule.Scheduler) -> None:
        self.scheduler = scheduler
        self.logged: list[str] = []
        self.chain_state = None

    @staticmethod
    def now() -> dt.datetime:
        return NOW

    def on_log(self, line: str, speak: bool = False, run: Any = None) -> None:
        self.logged.append(line)


def got(sched: schedule.Scheduler, sid: str) -> dict[str, Any]:
    """The schedule with that id, which must be there."""
    s = sched.get(sid)
    assert s is not None
    return s


@pytest.fixture(autouse=True)
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(schedule, "SCHEDULES", str(tmp_path / "schedules.json"))
    monkeypatch.setattr(chain, "CHAIN_FILE", str(tmp_path / "chain.json"))
    monkeypatch.setattr(settings, "profile_display", lambda key: key.split("\x1f")[0])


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
def boxes(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """Every box the player is shown: (text, style)."""
    shown: list[tuple[str, int]] = []

    def box(message: str, caption: str = "", style: int = wx.OK, *_a: object) -> int:
        shown.append((message, style))
        return wx.NO
    monkeypatch.setattr(wx, "MessageBox", box)
    return shown


def plan_dialog(frame: Any, name: str, follower: Any) -> Any:
    plans.save(dict(plans.PLAN_DEFAULTS, name=name, spots=[dict(map=5281, patrol="random")], end={"how": "start"}))
    d = gui_plan.PlanDialog(frame, plans.load(name), lambda: None, None, follower)
    d.EndModal = lambda code: None              # type: ignore[method-assign]
    return d


def test_renaming_a_plan_makes_what_names_it_follow_and_says_so_in_one_box(frame: Any,
                                                                             boxes: list[tuple[str, int]]) -> None:
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = sched.add({"item": "plan:Night", "character": HERO, "repeat": "daily", "time": "06:30", "date": "",
                     "days": [], "enabled": True}, NOW)["id"]
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    main = MainStandIn(sched)
    d = plan_dialog(frame, "Night", main)
    try:
        d.name.SetValue("Dawn")
        d.on_ok(None)
    finally:
        d.Destroy()
    assert plans.names() == ["Dawn"]
    assert got(sched, sid)["item"] == "plan:Dawn" and got(sched, sid)["enabled"] is True
    assert chain.load()[0][0].plan == "Dawn"
    assert [text for text, _style in boxes] == [
        "The plan Night is now called Dawn. What named Night names Dawn now: 1 schedule, 1 character chain row."]
    assert boxes[0][1] & wx.ICON_WARNING and not boxes[0][1] & (wx.YES_NO | wx.CANCEL)       # the one OK-only box
    assert main.logged == [boxes[0][0]]


def test_renaming_a_plan_nobody_names_says_nothing(frame: Any, boxes: list[tuple[str, int]]) -> None:
    d = plan_dialog(frame, "Night", MainStandIn(schedule.Scheduler(schedule.SCHEDULES)))
    try:
        d.name.SetValue("Dawn")
        d.on_ok(None)
    finally:
        d.Destroy()
    assert plans.names() == ["Dawn"] and boxes == []


def test_a_rename_that_only_changes_the_case_follows_nothing(frame: Any, boxes: list[tuple[str, int]]) -> None:
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = sched.add({"item": "plan:Night", "character": HERO, "repeat": "daily", "time": "06:30", "date": "",
                     "days": [], "enabled": True}, NOW)["id"]
    d = plan_dialog(frame, "Night", MainStandIn(sched))
    try:
        d.name.SetValue("night")
        d.on_ok(None)
    finally:
        d.Destroy()
    assert boxes == [] and got(sched, sid)["item"] == "plan:Night"


def test_renaming_a_script_makes_the_schedules_and_the_steps_follow(frame: Any, boxes: list[tuple[str, int]]) -> None:
    with open(plans.script_path("Chores"), "w", encoding="utf-8") as f:
        f.write("# x\n")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = sched.add({"item": "script:Chores", "character": HERO, "repeat": "daily", "time": "06:30", "date": "",
                     "days": [], "enabled": True}, NOW)["id"]
    settings.save_profile(HERO, {"trigger_sequences": {"before": {"steps": [
        {"action": "script:Chores", "delay": 0.0, "enabled": True, "deterministic": False}]}}})
    d = gui_scripts.ScriptDialog(frame, "Chores", MainStandIn(sched))
    try:
        d.name.SetValue("Errands")
        assert d.on_save(None)
    finally:
        d.Destroy()
    assert plans.script_names() == ["Errands"]
    assert got(sched, sid)["item"] == "script:Errands"
    assert settings.load_profile(HERO)["trigger_sequences"]["before"]["steps"][0]["action"] == "script:Errands"
    assert [text for text, _style in boxes] == [
        "The script Chores is now called Errands. What named Chores names Errands now: 1 schedule, "
        "1 Before or After list step."]


def test_a_chain_that_is_going_follows_a_renamed_plan_too(frame: Any, boxes: list[tuple[str, int]]) -> None:
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    main = MainStandIn(schedule.Scheduler(schedule.SCHEDULES))
    main.chain_state = chain.State(7, chain.load()[0])
    d = plan_dialog(frame, "Night", main)
    try:
        d.name.SetValue("Dawn")
        d.on_ok(None)
    finally:
        d.Destroy()
    assert [r.plan for r in main.chain_state.rows] == ["Dawn"] and chain.load()[0][0].plan == "Dawn"
