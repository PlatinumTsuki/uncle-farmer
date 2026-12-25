"""The Before/After lists and the chat filters keep the keys of a step or a filter that this version doesn't
know (a newer version's), and the chat filters keep the rows of the saved list they can't read."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from conftest import as_bot
from freeze_support import parsed, put
from test_script import FakeBot
from unclefarmer import chat_filters, jsonio, paths, settings
from unclefarmer.engine import profilecopy, triggers


# ---------------------------------------------------------------- the Before/After lists
NEWER_STEP: dict[str, Any] = {"action": "restock", "delay": 2.5, "enabled": True, "deterministic": True,
                              "zz_step": {"a": [1, 2]}}
# a step of an action this version doesn't have (a newer version's tool), with a key of its own
FOREIGN_STEP: dict[str, Any] = {"action": "zz_newer_tool", "delay": 3.0, "enabled": True, "deterministic": False,
                                "zz_step": {"price": [1, 2]}}


def profile(*steps: Any) -> dict[str, Any]:
    return {"trigger_sequences": {"before": {"steps": list(steps)}}}


def test_a_step_keeps_the_keys_a_newer_version_put_on_it_after_the_ones_it_knows() -> None:
    got = triggers.sequence(profile({"zz_first": 1, **NEWER_STEP}), "before")["steps"][0]
    assert got == {"action": "restock", "delay": 2.5, "enabled": True, "deterministic": True, "zz_first": 1,
                   "zz_step": {"a": [1, 2]}}
    assert list(got) == ["action", "delay", "enabled", "deterministic", "zz_first", "zz_step"]


def test_a_key_that_is_not_known_never_lets_a_step_past_the_checks_of_the_keys_that_are() -> None:
    for row in (NEWER_STEP, FOREIGN_STEP):                       # (a step of an action this version has, and one it hasn't)
        for bad in ({"delay": -1}, {"delay": 3601}, {"delay": "5"}, {"delay": True}, {"enabled": "yes"},
                    {"deterministic": 1}, {"action": 5}, {"action": None}):
            with pytest.raises(ValueError):
                triggers.sequence(profile(dict(row, **bad)), "before")
    with pytest.raises(ValueError):                              # (a step of nothing is not a step of a newer version's)
        triggers.sequence(profile({"delay": 1, "zz_step": 1}), "before")
    with pytest.raises(ValueError):                              # (a step that isn't an object)
        triggers.sequence(profile("restock"), "before")


# ---------------------------------------------------------------- a step of an action a newer version has
def test_the_known_actions_are_the_tools_the_scripts_and_the_keyboard_profiles() -> None:
    assert all(triggers.known(a) for a in ("restock", "script:Night", "keyboard:Hunting", "dungeon"))
    assert all(triggers.known(job) for job, _what in triggers.JOBS)          # (run_action refuses what isn't known: no job may be left out)
    assert all(triggers.known(tool) for tool, _what in triggers.TOOLS)
    assert not any(triggers.known(a) for a in ("zz_newer_tool", "", "script:", "script:  ", "keyboard:", "keyboard:  ",
                                                "RESTOCK", "restock "))


def test_a_step_of_an_action_this_version_does_not_have_stays_in_the_list_where_it_was_with_its_keys() -> None:
    first, last = triggers.step("restock", 2), triggers.step("clean_bag", deterministic=True)
    got = triggers.sequence(profile(first, FOREIGN_STEP, last), "before")["steps"]
    assert got == [first, FOREIGN_STEP, last] and list(got[1]) == list(FOREIGN_STEP)
    assert triggers.sequence({"trigger_sequences": {"after": {"steps": [FOREIGN_STEP]}}}, "after")["steps"] == [FOREIGN_STEP]


@pytest.mark.parametrize("action", ["script:", "keyboard:", "keyboard:   ", "", "Restock", "zz newer tool"])
def test_an_action_nothing_here_names_is_kept_as_it_is_whatever_it_looks_like(action: str) -> None:
    row = dict(FOREIGN_STEP, action=action)
    assert triggers.sequence(profile(row), "before")["steps"] == [row]


def test_a_step_that_is_off_keeps_its_mark_whatever_its_action_is() -> None:
    row = dict(FOREIGN_STEP, enabled=False, lost_item="script:Gone")
    assert triggers.sequence(profile(row), "before")["steps"] == [row]
    on = dict(FOREIGN_STEP, lost_item="script:Gone")                 # (a mark on a step that is on is no mark, as for any step)
    assert "lost_item" not in triggers.sequence(profile(on), "before")["steps"][0]


def test_a_list_with_a_step_of_a_newer_action_is_saved_and_read_again_the_same_twice() -> None:
    path = settings.profile_path("Hero")
    mine = {"before": {"steps": [triggers.step("restock"), FOREIGN_STEP], "zz_list": {"a": 1}}, "zz_stage": {"steps": [5]},
            "zz_top": 2}
    put(path, {"attack_keys": ["j"], "pk_mode": 2, "trigger_sequences": mine})
    for _ in range(2):
        p = settings.load_profile("Hero")
        p["trigger_sequences"] = triggers.lists(p, {s: triggers.sequence(p, s) for s in ("before", "after")})
        settings.save_profile("Hero", p)
    assert parsed(path)["trigger_sequences"] == {**mine, "after": {"steps": [dict(triggers.step(j, enabled=False))
                                                                           for j, _w in triggers.JOBS]}}


def test_the_keys_of_the_list_itself_and_of_the_container_a_newer_version_added_stay_with_them() -> None:
    p = {"trigger_sequences": {"before": {"steps": [triggers.step("restock")], "zz_list": {"a": 1}}, "zz_stage": 7}}
    assert triggers.sequence(p, "before") == {"steps": [triggers.step("restock")], "zz_list": {"a": 1}}
    both = {s: triggers.sequence(p, s) for s in ("before",)}
    assert triggers.lists(p, both) == {"before": {"steps": [triggers.step("restock")], "zz_list": {"a": 1}}, "zz_stage": 7}
    assert triggers.lists({}, both) == both and triggers.lists({"trigger_sequences": "nonsense"}, both) == both
    assert triggers.lists({"trigger_sequences": ["x"]}, both) == both


def test_the_list_window_gives_the_list_back_with_the_keys_it_was_given() -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import triggers as gui
    app = wx.GetApp() or wx.App(False)
    parent = wx.Frame(None)
    editor = gui.SequenceEditor(parent, {"steps": [triggers.step("restock")], "zz_list": {"a": 1}})
    editor.rows.append(triggers.step("clean_bag"))
    assert editor.value() == {"steps": [triggers.step("restock"), triggers.step("clean_bag")], "zz_list": {"a": 1}}
    parent.Destroy()
    app.ProcessPendingEvents()


def jobs_seen(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    def job(_b: Any, name: str, check_only: bool = False) -> None:
        seen.append(name)
    monkeypatch.setattr(triggers, "run_job", job)
    return seen


def test_such_a_step_is_listed_and_the_run_says_it_cant_run_it_and_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot()
    bot.p = profile(triggers.step("restock"), FOREIGN_STEP, triggers.step("clean_bag"))
    seen = jobs_seen(monkeypatch)
    said: list[str] = []

    def say(text: str, *_a: Any) -> None:
        said.append(text)
    done = triggers.run_stage(as_bot(bot), "before", say, bot.stop_event.is_set)
    assert done == [("restock", True), ("zz_newer_tool", False), ("clean_bag", True)] and seen == ["restock", "clean_bag"]
    assert any("doesn't have the action zz_newer_tool" in line for line in said)


def test_such_a_step_that_must_succeed_stops_the_list_and_one_that_is_off_is_not_run(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot()
    seen = jobs_seen(monkeypatch)
    bot.p = profile(dict(FOREIGN_STEP, deterministic=True), triggers.step("clean_bag"))
    with pytest.raises(triggers.TriggerFailed):
        triggers.run_stage(as_bot(bot), "before", bot.log, bot.stop_event.is_set)
    assert seen == []
    bot.p = profile(dict(FOREIGN_STEP, enabled=False, deterministic=True), triggers.step("clean_bag"))
    assert triggers.run_stage(as_bot(bot), "before", bot.log, bot.stop_event.is_set) == [("clean_bag", True)]
    assert seen == ["clean_bag"]


def test_the_day_script_leaves_such_a_step_out_and_says_so() -> None:
    from unclefarmer.engine import autopilot
    p = {"trigger_sequences": {"before": {"steps": [triggers.step("chores"), FOREIGN_STEP]},
                               "after": {"steps": [FOREIGN_STEP]}}}
    text = autopilot.day_script(p, "farm map=5281 minutes=60\n", lambda a: autopilot.step_text(p, a), "the day of Hero")
    assert "# left out: zz_newer_tool is an action this version doesn't have" in text
    assert "\nzz_newer_tool" not in text and text.count("left out: zz_newer_tool") == 2


def test_steps_with_such_an_action_are_copied_to_another_character_as_any_step_is() -> None:
    copied, added, same = profilecopy.steps(profile(triggers.step("clean_bag")), profile(FOREIGN_STEP), "before", replace=False)
    assert (added, same) == (1, 0) and copied[-1] == FOREIGN_STEP
    again, added, same = profilecopy.steps(profile(FOREIGN_STEP), profile(FOREIGN_STEP), "before", replace=False)
    assert (added, same) == (0, 1) and again == [FOREIGN_STEP]


def test_the_step_window_shows_such_a_step_says_it_and_gives_it_back_with_its_changes() -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import triggers as gui
    app = wx.GetApp() or wx.App(False)
    row = triggers.sequence(profile(FOREIGN_STEP), "before")["steps"][0]
    assert "this version doesn't have this action" in gui.SequenceEditor.state(row)
    assert gui.SequenceEditor.state(dict(row, enabled=False)) == "Disabled"
    with gui.StepEditor(None, row) as editor:
        assert editor.actions[editor.action.GetSelection()] == "zz_newer_tool"
        editor.delay.SetValue("9")
        editor.enabled.SetValue(False)
        assert editor.read() == {**FOREIGN_STEP, "delay": 9.0, "enabled": False}      # (the action and the key stay)
        editor.action.SetSelection(editor.actions.index("restock"))
        assert editor.read() == {**triggers.step("restock", 9, False), "zz_step": FOREIGN_STEP["zz_step"]}
    app.ProcessPendingEvents()


def test_the_list_window_keeps_such_a_step_through_a_move_and_a_toggle() -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import triggers as gui
    app = wx.GetApp() or wx.App(False)
    parent = wx.Frame(None)
    editor = gui.SequenceEditor(parent, triggers.sequence(profile(FOREIGN_STEP, triggers.step("clean_bag")), "before"))
    editor.list.SetSelection(0)
    editor.move(1)
    editor.toggle()
    assert [r["action"] for r in editor.value()["steps"]] == ["clean_bag", "zz_newer_tool"]
    assert editor.value()["steps"][1] == dict(FOREIGN_STEP, enabled=False)
    parent.Destroy()
    app.ProcessPendingEvents()


def test_a_step_without_anything_unknown_is_the_same_as_ever() -> None:
    row = triggers.step("restock", 3, True, False)
    assert triggers.sequence(profile(row), "before")["steps"] == [row] and list(row) == [
        "action", "delay", "enabled", "deterministic"]


def test_the_mark_of_a_step_that_is_on_is_still_not_kept_and_the_other_keys_stay() -> None:
    from unclefarmer import lostmark
    got = triggers.sequence(profile(dict(NEWER_STEP, **{lostmark.KEY: "script:Gone"})), "before")["steps"][0]
    assert lostmark.KEY not in got and got["zz_step"] == {"a": [1, 2]}


def test_steps_copied_from_another_character_keep_their_keys() -> None:
    mine = profile(triggers.step("clean_bag"))
    theirs = profile(NEWER_STEP)
    copied, added, same = profilecopy.steps(mine, theirs, "before", replace=False)
    assert (added, same) == (1, 0) and copied[-1] == NEWER_STEP
    assert profilecopy.steps(mine, theirs, "before", replace=True)[0] == [NEWER_STEP]


def test_the_step_window_gives_the_step_back_with_the_keys_it_was_given() -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import triggers as gui
    app = wx.GetApp() or wx.App(False)
    with gui.StepEditor(None, triggers.sequence(profile(NEWER_STEP), "before")["steps"][0]) as editor:
        editor.delay.SetValue("4")
        assert editor.read() == {**NEWER_STEP, "delay": 4.0}
    app.ProcessPendingEvents()


def test_the_step_window_keeps_the_keys_of_a_step_it_turns_off_for_a_deleted_script() -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import triggers as gui
    app = wx.GetApp() or wx.App(False)
    row = triggers.step("script:Gone", 1, False, False, "script:Gone")
    row["zz_step"] = 5
    with gui.StepEditor(None, row) as editor:
        got = editor.read()
    assert got["zz_step"] == 5 and got["action"] == "script:Gone" and got["enabled"] is False
    app.ProcessPendingEvents()


def test_a_profile_saved_with_a_step_that_has_extra_keys_writes_them_back() -> None:
    path = settings.profile_path("Hero")
    put(path, {"attack_keys": ["j"], "pk_mode": 2, "trigger_sequences": {"before": {"steps": [NEWER_STEP]}}})
    p = settings.load_profile("Hero")
    p["trigger_sequences"] = {"before": triggers.sequence(p, "before")}
    settings.save_profile("Hero", p)
    assert parsed(path)["trigger_sequences"]["before"]["steps"] == [NEWER_STEP]


# ---------------------------------------------------------------- the chat filters
ROW: dict[str, Any] = {"id": "a" * 32, "mode": "contains", "text": "buy", "enabled": True, "case_sensitive": False,
                       "zz_rule": {"color": [1, 2]}}
LATER_KIND: dict[str, Any] = {"id": "b" * 32, "mode": "regex-from-a-newer-version", "text": "x"}
STRANGE: dict[str, Any] = {"mode": 5}


def test_a_filter_keeps_the_keys_a_newer_version_put_on_it_when_the_list_is_saved() -> None:
    rules = chat_filters.load({"chat_filters": [ROW]})
    assert rules == [chat_filters.Filter("a" * 32, "contains", "buy", True, False)]       # (they are no part of what a rule is)
    assert chat_filters.dump(rules) == [ROW] and list(chat_filters.dump(rules)[0]) == list(ROW)


def test_a_filter_without_anything_unknown_is_dumped_as_ever() -> None:
    row = {"id": "a" * 32, "mode": "exact", "text": "hello", "enabled": False, "case_sensitive": True}
    assert chat_filters.dump(chat_filters.load({"chat_filters": [row]})) == [row]


def test_a_filter_edited_or_switched_off_keeps_its_keys() -> None:
    rules = chat_filters.load({"chat_filters": [ROW]})
    edited = chat_filters.make_filter("exact", "sell", True, True, rules[0].id)
    got = chat_filters.add(rules, edited)
    assert chat_filters.dump(got) == [dict(ROW, mode="exact", text="sell", case_sensitive=True)]
    assert chat_filters.dump(chat_filters.restore(rules, "buy now"))[0]["zz_rule"] == {"color": [1, 2]}
    assert chat_filters.dump(chat_filters.restore(rules, "buy now"))[0]["enabled"] is False


def test_a_new_filter_has_no_keys_but_its_own() -> None:
    rules = chat_filters.add(chat_filters.load({"chat_filters": [ROW]}), chat_filters.make_filter("exact", "new"))
    assert list(chat_filters.dump(rules)[1]) == ["id", "mode", "text", "enabled", "case_sensitive"]


def test_the_rows_of_the_saved_list_this_version_cant_read_stay_where_they_were_when_it_saves() -> None:
    on_file = [ROW, LATER_KIND, STRANGE, dict(ROW, id="c" * 32, text="sell", zz_rule=7)]
    rules = chat_filters.load({"chat_filters": on_file})
    assert [r.text for r in rules] == ["buy", "sell"]
    assert chat_filters.dump_over(rules, on_file) == on_file
    assert chat_filters.dump_over(rules[1:], on_file) == [LATER_KIND, STRANGE, on_file[3]]        # the first one deleted
    assert chat_filters.dump_over([], on_file) == [LATER_KIND, STRANGE]
    again = chat_filters.dump_over(rules, on_file)
    assert chat_filters.dump_over(rules, again) == again


@pytest.mark.parametrize("on_file", [None, "text", {"a": 1}, 5])
def test_a_saved_list_that_is_not_a_list_has_nothing_to_put_back(on_file: object) -> None:
    rules = chat_filters.load({"chat_filters": [ROW]})
    assert chat_filters.dump_over(rules, on_file) == [ROW]


def test_the_filters_saved_through_the_chat_window_keep_what_it_cant_read() -> None:
    put(paths.SETTINGS, {"language": "fr", "chat_filters": [ROW, LATER_KIND]})
    current = settings.load_app().get("chat_filters")
    rules = chat_filters.add(chat_filters.load({"chat_filters": current}), chat_filters.make_filter("exact", "new"))
    settings.update_app({"chat_filters": chat_filters.dump_over(rules, current)})
    after = parsed(paths.SETTINGS)
    assert after["language"] == "fr" and after["chat_filters"][:2] == [ROW, LATER_KIND] and len(after["chat_filters"]) == 3


def test_a_filter_list_is_a_fixed_point_with_the_rows_kept() -> None:
    put(paths.SETTINGS, {"chat_filters": [ROW, LATER_KIND]})
    for _ in range(2):
        current = settings.load_app().get("chat_filters")
        settings.update_app({"chat_filters": chat_filters.dump_over(chat_filters.load({"chat_filters": current}), current)})
    assert parsed(paths.SETTINGS)["chat_filters"] == [ROW, LATER_KIND]
    assert copy.deepcopy(jsonio.is_array(parsed(paths.SETTINGS)["chat_filters"]))
