# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""Deleting a plan, a script or a keyboard profile says what still points at it.

Schedules, the character chain, the Triggers lists, the Autopilot day and the scripts name plans,
scripts and keyboard profiles by name. Deleting one used to leave them pointing at nothing, found
out when a scheduled run failed in the night. Now the question names who still uses it, and the
answer is the player's."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
from typing import Any

import pytest
import wx

from unclefarmer import paths, schedule, settings
from unclefarmer.engine import chain, keyboard, plan as plans, uses
from unclefarmer.gui.keyboard import KeyboardDialog
from unclefarmer.gui.mainparts import editing

HERO = "Hero\x1fS1\x1f1"
BOB = "Bob\x1fS1\x1f2"


def short(key: str) -> str:
    return key.split("\x1f")[0]


@pytest.fixture(autouse=True)
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(schedule, "SCHEDULES", str(tmp_path / "schedules.json"))
    monkeypatch.setattr(chain, "CHAIN_FILE", str(tmp_path / "chain.json"))
    monkeypatch.setattr(settings, "profile_display", short)


def add_schedule(item: str, character: str = HERO) -> None:
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sched.add({"item": item, "character": character, "repeat": schedule.DAILY, "time": "06:30", "date": "",
               "days": [], "enabled": True}, dt.datetime(2026, 12, 1, 10, 0))


def steps(*actions: str, stage: str = "before") -> dict[str, Any]:
    return {"trigger_sequences": {stage: {"steps": [
        {"action": a, "delay": 0, "enabled": True, "deterministic": False} for a in actions]}}}


def write_script(name: str, text: str) -> None:
    with open(plans.script_path(name), "w", encoding="utf-8") as f:
        f.write(text)


def test_nothing_uses_a_plan_nobody_names() -> None:
    assert uses.of("plan", "Night") == []
    assert uses.of("script", "Night") == [] and uses.of("keyboard", "Night") == []


def test_a_plan_is_used_by_schedules_the_chain_and_an_autopilot_day() -> None:
    add_schedule("plan:Night")
    add_schedule("plan:Other", BOB)
    chain.save([chain.Row(HERO, "plan", "night"), chain.Row(BOB, "autopilot")], "stay")
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night"})
    settings.save_profile(BOB, {"autopilot_plan": "plan:Night", "autopilot_farm": "best"})   # not farming with it
    lines = uses.of("plan", "Night")
    assert len(lines) == 3
    assert any("schedule" in x and "Hero" in x and "every day at 06:30" in x for x in lines)
    assert any("chain" in x and "Hero" in x for x in lines)
    assert any("Autopilot" in x and "Hero" in x for x in lines)
    assert not any("Bob" in x for x in lines)


def test_a_script_is_used_by_schedules_and_the_triggers_lists() -> None:
    add_schedule("script:Chores")
    settings.save_profile(HERO, steps("sell_shards", "script:Chores"))
    settings.save_profile(BOB, steps("script:Chores", stage="after"))
    settings.save_profile("Cy", steps("script:Elsewhere"))
    lines = uses.of("script", "Chores")
    assert len(lines) == 3
    assert any("Before farming" in x and "Hero" in x for x in lines)
    assert any("After farming" in x and "Bob" in x for x in lines)
    assert not any("Cy" in x for x in lines)


def test_a_keyboard_profile_is_used_by_lists_and_scripts() -> None:
    settings.save_profile(HERO, steps(keyboard.ACTION_PREFIX + "Mounts"))
    write_script("Morning", "# x\nkeyboard_profile 'Mounts'\nfarm\n")
    write_script("Other", "keyboard_profile 'Fight'\n")
    write_script("Commented", "# keyboard_profile 'Mounts'\n")
    lines = uses.of("keyboard", "Mounts")
    assert len(lines) == 2
    assert any("Hero" in x for x in lines) and any("Morning" in x for x in lines)


def test_a_keyboard_profile_another_scope_still_holds_is_not_missed() -> None:
    mine = keyboard.Profile(phrases={1: "x"}).model_dump(mode="json")
    keyboard.store(HERO, "character", "Mounts", mine)
    keyboard.store(HERO, "all", "Mounts", mine)
    settings.save_profile(HERO, dict(settings.load_profile(HERO), **steps(keyboard.ACTION_PREFIX + "Mounts")))
    assert uses.of("keyboard", "Mounts", character=HERO, scope="character") == []   # "all" still has it
    assert len(uses.of("keyboard", "Mounts", character=HERO, scope="all")) == 0      # its own still has it
    keyboard.store(HERO, "all", "Mounts", None)
    assert len(uses.of("keyboard", "Mounts", character=HERO, scope="character")) == 1


def test_a_class_profile_only_counts_for_that_class() -> None:
    mine = keyboard.Profile(phrases={1: "x"}).model_dump(mode="json")
    keyboard.store(HERO, "class", "Mounts", mine, "Hunter")
    settings.save_profile(HERO, dict(steps(keyboard.ACTION_PREFIX + "Mounts"), scan={"class": "Hunter"}))
    settings.save_profile(BOB, dict(steps(keyboard.ACTION_PREFIX + "Mounts"), scan={"class": "Mage"}))
    lines = uses.of("keyboard", "Mounts", character=HERO, scope="class", cls="Hunter")
    assert len(lines) == 1 and "Hero" in lines[0]


def test_a_few_lines_are_listed_and_the_rest_counted() -> None:
    for n in range(12):
        add_schedule("script:Chores", "C%d\x1fS1\x1f%d" % (n, n))
    lines = uses.of("script", "Chores")
    assert len(lines) == uses.MOST + 1 and "4" in lines[-1]


def test_broken_files_never_stop_the_question(allow_ignored_failures: None) -> None:
    with open(schedule.SCHEDULES, "w", encoding="utf-8") as f:
        f.write("{not json")
    with open(chain.CHAIN_FILE, "w", encoding="utf-8") as f:
        f.write("[")
    with open(os.path.join(paths.PROFILES, "Weird.json"), "w", encoding="utf-8") as f:
        f.write('{"trigger_sequences": 5}')
    write_script("Morning", "keyboard_profile 'unclosed\n")
    assert uses.of("plan", "Night") == [] and uses.of("keyboard", "Mounts") == []


# ---------------------------------------------------------------- the windows
class Seen:
    """The two questions the windows can ask: the plain one, and the one that warns."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.warned: list[str] = []
        self.answer = True

    def ask(self, _parent: object, text: str, _title: str | None = None) -> bool:
        self.asked.append(text)
        return True

    def warn(self, _parent: object, text: str, _title: str | None = None) -> bool:
        self.warned.append(text)
        return self.answer


def fake_frame(item: tuple[str, str] | None) -> Any:
    class Frame:
        refilled = 0

        def __init__(self) -> None:
            self.disabled: list[tuple[str, str, list[Any]]] = []

        def active_item(self) -> tuple[str, str] | None:
            return item

        def fill_runs(self, *a: Any) -> None:
            self.refilled += 1

        def lost_found(self, kind: str, name: str, **where: Any) -> Any:         # (LostItemsMixin)
            return uses.found(kind, name, **where)

        def lost_after_delete(self, kind: str, name: str, refs: Any, parent: Any = None) -> None:
            self.disabled.append((kind, name, list(refs)))
    return Frame()


def test_deleting_a_plan_that_is_used_asks_with_the_users_and_no_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    plans.save(dict(plans.PLAN_DEFAULTS, name="Night", spots=[]))
    add_schedule("plan:Night")
    seen = Seen()
    monkeypatch.setattr(editing, "ask", seen.ask)
    monkeypatch.setattr(editing, "ask_warning", seen.warn)
    f = fake_frame(("plan", "Night"))
    seen.answer = False
    editing.EditingMixin.delete_selected(f)
    assert "Night" in seen.warned[0] and "schedule" in seen.warned[0] and seen.asked == []
    assert "disabled, not deleted" in seen.warned[0]      # the question says what will be turned off
    assert "Night" in plans.names()                       # declined: kept
    assert f.disabled == []                               # declined: nothing was turned off either
    seen.answer = True
    editing.EditingMixin.delete_selected(f)
    assert "Night" not in plans.names() and f.refilled == 1
    assert [(kind, name, len(refs)) for kind, name, refs in f.disabled] == [("plan", "Night", 1)]


def test_a_file_that_cannot_be_read_makes_the_window_warn_even_when_nothing_else_names_the_plan(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty list is not "nothing names it" when the schedules could not be looked in: the question that says so
    is asked (never the plain one), and nothing is disabled."""
    plans.save(dict(plans.PLAN_DEFAULTS, name="Night", spots=[]))
    Path(schedule.SCHEDULES).write_text("{ this is not json", encoding="utf-8")
    seen = Seen()
    monkeypatch.setattr(editing, "ask", seen.ask)
    monkeypatch.setattr(editing, "ask_warning", seen.warn)
    f = fake_frame(("plan", "Night"))
    refs = f.lost_found("plan", "Night")
    assert list(refs) == [] and refs.unreadable == ["schedule"] and refs.worth_asking
    seen.answer = False
    editing.EditingMixin.delete_selected(f)
    assert seen.asked == [] and len(seen.warned) == 1
    assert "Couldn't look in: the schedules" in seen.warned[0] and "Night" in plans.names()      # declined: kept
    seen.answer = True
    editing.EditingMixin.delete_selected(f)
    assert "Night" not in plans.names()
    assert [(kind, name, len(refs)) for kind, name, refs in f.disabled] == [("plan", "Night", 0)]


def test_a_keyboard_window_warns_too_when_a_place_could_not_be_read(monkeypatch: pytest.MonkeyPatch) -> None:
    app = wx.GetApp() or wx.App(False)
    keyboard.store(HERO, "character", "Mounts", keyboard.Profile(phrases={1: "x"}).model_dump(mode="json"))

    def broken(*_a: object, **_k: object) -> list[uses.Ref]:
        raise OSError("held by another program")
    monkeypatch.setattr(uses, "_lists", broken)
    seen = Seen()
    seen.answer = False
    monkeypatch.setattr("unclefarmer.gui.keyboard.ask_warning", seen.warn)
    monkeypatch.setattr("unclefarmer.gui.keyboard.ask", seen.ask)
    with KeyboardDialog(None, HERO, 42) as dialog:
        dialog._load("character", "Mounts")
        dialog._delete(wx.CommandEvent())
    assert seen.asked == [] and len(seen.warned) == 1 and "Couldn't look in: the Before and After farming lists" in seen.warned[0]
    assert keyboard.find(settings.load_profile(HERO), "Mounts") is not None        # declined: kept
    app.ProcessPendingEvents()


def test_deleting_a_plan_nobody_uses_asks_the_old_question(monkeypatch: pytest.MonkeyPatch) -> None:
    plans.save(dict(plans.PLAN_DEFAULTS, name="Night", spots=[]))
    seen = Seen()
    monkeypatch.setattr(editing, "ask", seen.ask)
    monkeypatch.setattr(editing, "ask_warning", seen.warn)
    editing.EditingMixin.delete_selected(fake_frame(("plan", "Night")))
    assert seen.asked == ["Delete Night? This can't be undone."] and seen.warned == []


def test_deleting_a_keyboard_profile_that_is_used_names_who(monkeypatch: pytest.MonkeyPatch) -> None:
    app = wx.GetApp() or wx.App(False)
    mine = keyboard.Profile(phrases={1: "x"}).model_dump(mode="json")
    keyboard.store(HERO, "character", "Mounts", mine)
    settings.save_profile(HERO, dict(settings.load_profile(HERO), **steps(keyboard.ACTION_PREFIX + "Mounts")))
    seen = Seen()
    seen.answer = False
    monkeypatch.setattr("unclefarmer.gui.keyboard.ask_warning", seen.warn)
    with KeyboardDialog(None, HERO, 42) as dialog:
        dialog._load("character", "Mounts")
        dialog._delete(wx.CommandEvent())
    assert len(seen.warned) == 1 and "Mounts" in seen.warned[0] and "Before farming" in seen.warned[0]
    assert keyboard.find(settings.load_profile(HERO), "Mounts") is not None        # declined: kept
    app.ProcessPendingEvents()
