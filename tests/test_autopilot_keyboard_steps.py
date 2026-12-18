"""Run, Autopilot with a keyboard-profile step in a Before or After farming list: the script of the day
writes it as the script command, and the window can edit it."""
from __future__ import annotations

from typing import Any

import pytest

from unclefarmer import settings
from unclefarmer.engine import autopilot, keyboard, script, triggers

wx = pytest.importorskip("wx")


def profile(**kw: Any) -> dict[str, Any]:
    p = dict(settings.PROFILE_DEFAULTS)
    p.update(kw)
    return p


def keyboard_lists(before: str, after: str) -> dict[str, Any]:
    return {"before": {"steps": [triggers.step(keyboard.ACTION_PREFIX + before)]},
            "after": {"steps": [triggers.step(keyboard.ACTION_PREFIX + after, 5)]}}


def test_a_keyboard_step_is_written_as_the_script_command() -> None:
    p = profile(trigger_sequences=keyboard_lists("Hunting", "Selling set"))
    assert autopilot.step_text(p, "keyboard:Hunting") == "keyboard_profile Hunting\n"
    assert autopilot.step_text(p, "keyboard:Selling set") == "keyboard_profile 'Selling set'\n"
    assert autopilot.step_text(p, "keyboard:Selling set") == keyboard.command("Selling set") + "\n"


def test_the_day_with_keyboard_steps_is_a_valid_script() -> None:
    p = profile(trigger_sequences=keyboard_lists("Hunting", "Selling set"))
    text = autopilot.day_script(p, "farm map=5281 minutes=60\n", lambda a: autopilot.step_text(p, a), "the day of Hero")
    main, _subs, on_stop = script.parse(text)                 # a ScriptError here is a day that can't start
    assert [n.kind for n in main] == ["triggers", "keyboard_profile", "farm"]
    assert main[1].opts["name"] == "Hunting"
    assert [n.kind for n in on_stop] == ["keyboard_profile", "wait"] and on_stop[0].opts["name"] == "Selling set"


def test_a_tool_step_is_written_as_before() -> None:
    p = profile(trigger_sequences={"before": {"steps": [triggers.step("chores")]}, "after": {"steps": []}})
    assert autopilot.step_text(p, "chores") == "chores\n"


def test_the_window_edits_a_keyboard_step_it_lists() -> None:
    from unclefarmer.gui.autopilot import AutopilotDialog
    from unclefarmer.gui.triggers import StepEditor
    _app = wx.GetApp() or wx.App(False)
    layout = keyboard.Profile().model_dump(mode="json")
    settings.save_profile("Hero", profile(keyboard_profiles={"Hunting": layout, "Selling set": layout},
                                          trigger_sequences=keyboard_lists("Hunting", "Selling set")))
    frame = wx.Frame(None)
    d = AutopilotDialog(frame, "Hero", [("plan", "margit")], None)
    try:
        for stage, name in (("before", "Hunting"), ("after", "Selling set")):
            editor = d.editors[stage]
            assert keyboard.ACTION_PREFIX + name in [row["action"] for row in editor.rows]
            with StepEditor(editor, editor.rows[0], keyboard_names=editor.keyboard_names) as step_editor:
                step_editor.delay.SetValue("12")
                assert step_editor.read()["action"] == keyboard.ACTION_PREFIX + name
                assert step_editor.read()["delay"] == 12
            assert keyboard.ACTION_PREFIX + name in StepEditor(editor, keyboard_names=editor.keyboard_names).actions
    finally:
        d.Destroy()
        frame.Destroy()


def test_a_keyboard_step_whose_profile_is_gone_still_says_so() -> None:
    from unclefarmer.gui.autopilot import AutopilotDialog
    from unclefarmer.gui.triggers import StepEditor
    _app = wx.GetApp() or wx.App(False)
    settings.save_profile("Hero", profile(trigger_sequences=keyboard_lists("Deleted", "Deleted")))
    frame = wx.Frame(None)
    d = AutopilotDialog(frame, "Hero", [("plan", "margit")], None)
    try:
        editor = d.editors["before"]
        with StepEditor(editor, editor.rows[0], keyboard_names=editor.keyboard_names) as step_editor:
            with pytest.raises(ValueError, match="no longer exists"):
                step_editor.read()
    finally:
        d.Destroy()
        frame.Destroy()
