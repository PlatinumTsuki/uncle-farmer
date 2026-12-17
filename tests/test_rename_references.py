# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""Renaming a plan or a script says what still uses the old name, as deleting one does: the schedules, the
character chain, the Triggers lists and the Autopilot day name them, and nothing follows a rename. The
warning only tells (the new name is already saved): it never blocks and never asks."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from unclefarmer import schedule, settings  # noqa: E402
from unclefarmer.engine import chain, plan as plans, uses  # noqa: E402
from unclefarmer.gui import plan as gui_plan, scripts as gui_scripts  # noqa: E402

HERO = "Hero\x1fS1\x1f1"


@pytest.fixture(autouse=True)
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(schedule, "SCHEDULES", str(tmp_path / "schedules.json"))
    monkeypatch.setattr(chain, "CHAIN_FILE", str(tmp_path / "chain.json"))
    def short(key: str) -> str:
        return key.split("\x1f")[0]
    monkeypatch.setattr(settings, "profile_display", short)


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
def told(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every box the player is shown, whatever its kind; questions are answered No."""
    shown: list[str] = []

    def box(message: str, *_a: object, **_k: object) -> int:
        shown.append(message)
        return wx.NO
    monkeypatch.setattr(wx, "MessageBox", box)
    return shown


def add_schedule(item: str) -> None:
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sched.add({"item": item, "character": HERO, "repeat": schedule.DAILY, "time": "06:30", "date": "",
               "days": [], "enabled": True}, dt.datetime(2026, 12, 1, 10, 0))


def plan_dialog(frame: Any, name: str) -> Any:
    old = dict(plans.PLAN_DEFAULTS, name=name, spots=[dict(map=5281, patrol="random")], end={"how": "start"})
    plans.save(old)
    d = gui_plan.PlanDialog(frame, plans.load(name), lambda: None)
    d.EndModal = lambda code: None              # type: ignore[method-assign]
    return d


def test_renaming_a_plan_that_is_used_says_who_still_has_the_old_name(frame: Any, told: list[str]) -> None:
    add_schedule("plan:Night")
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    d = plan_dialog(frame, "Night")
    try:
        d.name.SetValue("Dawn")
        d.on_ok(None)
    finally:
        d.Destroy()
    assert plans.names() == ["Dawn"]                            # the rename itself was done
    assert len(told) == 1 and "Night" in told[0] and "Dawn" in told[0]
    assert "schedule" in told[0] and "character chain" in told[0] and "Hero" in told[0]


def test_renaming_a_plan_nobody_uses_says_nothing(frame: Any, told: list[str]) -> None:
    d = plan_dialog(frame, "Night")
    try:
        d.name.SetValue("Dawn")
        d.on_ok(None)
    finally:
        d.Destroy()
    assert plans.names() == ["Dawn"] and told == []


def test_saving_a_plan_under_its_own_name_or_with_another_case_says_nothing(frame: Any, told: list[str]) -> None:
    add_schedule("plan:Night")
    d = plan_dialog(frame, "Night")
    try:
        d.on_ok(None)
        d.name.SetValue("night")
        d.on_ok(None)
    finally:
        d.Destroy()
    assert told == []


def test_renaming_a_script_says_who_still_has_the_old_name(frame: Any, told: list[str], tmp_path: Path) -> None:
    add_schedule("script:Chores")
    with open(plans.script_path("Chores"), "w", encoding="utf-8") as f:
        f.write("# x\n")
    d = gui_scripts.ScriptDialog(frame, "Chores")
    try:
        d.name.SetValue("Errands")
        assert d.on_save(None)
    finally:
        d.Destroy()
    assert plans.script_names() == ["Errands"]
    assert len(told) == 1 and "Chores" in told[0] and "Errands" in told[0] and "schedule" in told[0]


def test_the_uses_of_a_name_that_cannot_be_read_never_stop_a_rename(frame: Any, told: list[str],
                                                                    monkeypatch: pytest.MonkeyPatch,
                                                                    allow_ignored_failures: None) -> None:
    def broken(*_a: object, **_k: object) -> list[str]:
        raise RuntimeError("unreadable")
    monkeypatch.setattr(uses, "_schedules", broken)             # one place that can't be read...
    monkeypatch.setattr(uses, "_chain", broken)
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night"})       # the one place that still can be read
    d = plan_dialog(frame, "Night")
    try:
        d.name.SetValue("Dawn")
        d.on_ok(None)
    finally:
        d.Destroy()
    assert plans.names() == ["Dawn"]
    assert len(told) == 1 and "Autopilot" in told[0] and "schedule" not in told[0]
