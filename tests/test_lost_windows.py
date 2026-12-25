# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false, reportUnusedImport=false
"""What a deleted plan, script or keyboard profile leaves behind, in the windows (gui/mainparts/lostitems.py,
gui/disabled.py and the windows where the disabled things are set): the box after a deletion, what is enabled
again when the thing is made again, the chain that leaves a disabled row out BEFORE it changes the game's
character, the list of disabled items, and the repair by editing (a schedule, a step, an Autopilot day or a
chain row pointed at something that is there is enabled with it, and what is still off stays listed)."""

from __future__ import annotations

import datetime as dt
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from gesture_tools import menu_of, press  # noqa: E402
from test_chain_window import A, B, Frame as ChainFrame, ended, go, later  # noqa: E402, F401
from unclefarmer import lostmark, schedule, settings, speech  # noqa: E402
from unclefarmer.engine import autopilot, chain, keyboard, lost, plan as plans, resume, triggers, uses  # noqa: E402
from unclefarmer.gui import autopilot as gui_autopilot, chain as gui_chain, disabled, keyboard as gui_keyboard  # noqa: E402
from unclefarmer.gui import schedules as gui_schedules, triggers as gui_triggers  # noqa: E402
from unclefarmer.gui.mainparts import carryon, lostitems, runs  # noqa: E402

HERO, BOB = A, B
NOW = dt.datetime(2026, 12, 22, 12, 0)
LATER = NOW + dt.timedelta(hours=2)


@pytest.fixture
def window() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    try:
        frame = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield frame
    frame.Destroy()
    app.ProcessPendingEvents()


@pytest.fixture(autouse=True)
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(schedule, "SCHEDULES", str(tmp_path / "schedules.json"))
    monkeypatch.setattr(chain, "CHAIN_FILE", str(tmp_path / "chain.json"))
    monkeypatch.setattr(settings, "profile_display", lambda key: key.split("\x1f")[0])
    monkeypatch.setattr(lostitems, "SAY_LATER_MS", 0)
    monkeypatch.setattr(disabled, "SPEAK_LATER_MS", 0)


@pytest.fixture
def spoken(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    said: list[str] = []
    monkeypatch.setattr(speech, "speak", lambda text, interrupt=False: said.append(text) or True)
    return said


@pytest.fixture
def boxes(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Every box shown by the windows below: (kind, text). Questions are answered Yes."""
    shown: list[tuple[str, str]] = []

    def box(kind: str) -> Any:
        def show(_parent: Any, text: str, _title: str | None = None) -> bool:
            shown.append((kind, text))
            return True
        return show
    for module in (lostitems, disabled, gui_keyboard, gui_chain, gui_autopilot):
        for name, kind in (("warn", "warn"), ("error", "error"), ("ask_warning", "ask_warning"), ("ask", "ask")):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, box(kind))
    return shown


def got(sched: schedule.Scheduler | None, sid: str) -> dict[str, Any]:
    """The schedule with that id, which must be there."""
    s = sched.get(sid) if sched is not None else None
    assert s is not None
    return s


def make_plan(name: str) -> None:
    plans.save(dict(plans.PLAN_DEFAULTS, name=name, spots=[]))


def write_script(name: str, text: str = "# x\n") -> None:
    with open(plans.script_path(name), "w", encoding="utf-8") as f:
        f.write(text)


def step_row(action: str, enabled: bool = True, deterministic: bool = False, **more: Any) -> dict[str, Any]:
    return {"action": action, "delay": 0.0, "enabled": enabled, "deterministic": deterministic, **more}


def add(sched: schedule.Scheduler, item: str, character: str = HERO) -> dict[str, Any]:
    return sched.add({"item": item, "character": character, "repeat": "daily", "time": "06:30", "date": "", "days": [],
                      "enabled": True}, NOW)


class MainStandIn(lostitems.LostItemsMixin):
    """The main window as far as the part knows it."""
    destroyed = False

    def __init__(self, scheduler: schedule.Scheduler | None) -> None:
        self.scheduler = scheduler
        self.said: list[tuple[str, bool]] = []
        self.logged: list[str] = []
        self.filled = 0
        self.chain_state: chain.State | None = None
        self.items: list[tuple[str, str]] = []
        self.s: dict[str, Any] = {}

    @staticmethod
    def now() -> dt.datetime:
        return LATER

    def say(self, text: str, run: Any = None, event: bool = False) -> None:
        self.said.append((text, event))

    def on_log(self, line: str, speak: bool = False, run: Any = None) -> None:
        self.logged.append(line)

    def fill_runs(self, select: Any = None) -> None:
        self.filled += 1


def deleted_plan(frame: MainStandIn, name: str = "Night") -> None:
    refs = frame.lost_found("plan", name)
    plans.delete(name)
    frame.lost_after_delete("plan", name, refs)


# ---------------------------------------------------------------- the main window
def test_the_box_after_a_deletion_says_what_was_disabled_and_the_log_keeps_a_line_each(
        boxes: list[tuple[str, str]]) -> None:
    make_plan("Night")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    add(sched, "plan:Night")
    add(sched, "plan:Night", BOB)
    f = MainStandIn(sched)
    deleted_plan(f)
    assert [kind for kind, _text in boxes] == ["warn"]                      # one box, read when it opens
    assert boxes[0][1].startswith("Deleted plan Night. Disabled, not deleted: 2 schedules.")
    assert f.lost_pending is True and f.logged == [boxes[0][1]]
    assert not any(s["enabled"] for s in sched.items)


def test_nothing_is_said_when_nothing_named_what_was_deleted(boxes: list[tuple[str, str]]) -> None:
    make_plan("Night")
    f = MainStandIn(schedule.Scheduler(schedule.SCHEDULES))
    deleted_plan(f)
    assert boxes == [] and f.logged == [] and f.lost_pending is False


def test_a_plan_made_again_enables_what_its_deletion_disabled_and_says_so(boxes: list[tuple[str, str]]) -> None:
    make_plan("Night")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = add(sched, "plan:Night")["id"]
    f = MainStandIn(sched)
    deleted_plan(f)
    f.restore_lost()
    assert f.said == [] and not got(sched, sid)["enabled"]                    # not there yet
    make_plan("Night")
    f.restore_lost()
    assert got(sched, sid)["enabled"] is True and f.lost_pending is False
    assert [event for _text, event in f.said] == [False] and "Enabled again: 1 schedule." in f.said[0][0]


def test_a_schedule_that_stays_disabled_is_said_once_however_often_the_window_looks(
        boxes: list[tuple[str, str]]) -> None:
    """fill_runs and every step of a chain look again: the sentence about a day that has passed is for the first look."""
    make_plan("Night")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = sched.add({"item": "plan:Night", "character": HERO, "repeat": "once", "time": "06:30", "date": "2026-12-23",
                     "days": [], "enabled": True}, NOW)["id"]
    f = MainStandIn(sched)
    deleted_plan(f)
    make_plan("Night")
    far = dt.datetime(2026, 12, 30, 9, 0)
    f.now = lambda: far
    for _look in range(4):
        assert f.restore_lost() is False
    assert [text for text, _event in f.said] == [
        "Some schedules stay disabled because their day has passed: Run, Disabled items lists them."]
    assert f.lost_pending is True and not got(sched, sid)["enabled"]         # (still listed, still looked after)
    # a new start of the app is a new first look
    again = MainStandIn(sched)
    again.now = lambda: far
    again.restore_lost(start=True)
    assert [text for text, _event in again.said] == [
        "Some schedules stay disabled because their day has passed: Run, Disabled items lists them.",
        "One item is disabled: Run, Disabled items lists it."]


def test_what_is_still_disabled_is_known_by_a_fresh_look_not_by_a_count(boxes: list[tuple[str, str]]) -> None:
    """Two steps naming one script, and a schedule naming a plan: making only the script again must not make the
    window think nothing is disabled (it would stop looking, and say nothing at the start)."""
    make_plan("Night")
    write_script("Chores")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = add(sched, "plan:Night")["id"]
    settings.save_profile(HERO, {"trigger_sequences": {"before": {"steps": [
        step_row("script:Chores"), step_row("script:Chores")]}}})
    f = MainStandIn(sched)
    deleted_plan(f, "Night")
    refs = f.lost_found("script", "Chores")
    Path(plans.script_path("Chores")).unlink()
    f.lost_after_delete("script", "Chores", refs)
    write_script("Chores")
    assert f.restore_lost() is True
    assert f.lost_pending is True and not got(sched, sid)["enabled"]
    make_plan("Night")
    assert f.restore_lost() is True
    assert f.lost_pending is False and got(sched, sid)["enabled"] is True
    assert f.restore_lost() is False


def test_the_files_are_only_looked_at_while_something_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*_a: object, **_k: object) -> Any:
        raise AssertionError("looked at the files for nothing")
    monkeypatch.setattr(lost, "restore", never)
    f = MainStandIn(schedule.Scheduler(schedule.SCHEDULES))
    f.restore_lost()                                                         # (what fill_runs does after every change)
    assert f.said == []


def test_at_the_start_what_was_made_again_meanwhile_is_enabled_and_the_rest_is_recalled(
        boxes: list[tuple[str, str]]) -> None:
    make_plan("Night")
    make_plan("Dawn")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    back, gone = add(sched, "plan:Night")["id"], add(sched, "plan:Dawn")["id"]
    f = MainStandIn(sched)
    deleted_plan(f, "Night")
    deleted_plan(f, "Dawn")
    make_plan("Night")                                                       # placed while the app was closed
    again = MainStandIn(schedule.Scheduler(schedule.SCHEDULES))
    again.restore_lost(start=True)                                           # (the app starts: no flag yet)
    assert [(text, event) for text, event in again.said] == [
        ("Enabled again: 1 schedule. What they named is there again: plan Night.", True),
        ("One item is disabled: Run, Disabled items lists it.", True)]
    assert again.lost_pending is True
    assert got(again.scheduler, back)["enabled"] and not got(again.scheduler, gone)["enabled"]


def test_nothing_disabled_at_the_start_says_nothing_and_looks_no_more() -> None:
    f = MainStandIn(schedule.Scheduler(schedule.SCHEDULES))
    f.restore_lost(start=True)
    assert f.said == [] and f.lost_pending is False


def test_a_chain_that_is_going_keeps_up_with_the_marks(monkeypatch: pytest.MonkeyPatch) -> None:
    chain.save([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid"), chain.Row("Cy", "gather")], "stay")
    f = MainStandIn(None)
    f.chain_state = chain.State(7, chain.load()[0])
    f.chain_state.current = f.chain_state.rows[0]
    chain.edit_rows(lambda row: row.update({"lost_item": "plan:Mermaid"}) is None if row["profile"] == B else False)
    f.refresh_chain_rows()
    assert [r.lost for r in f.chain_state.rows] == ["", "plan:Mermaid", ""]
    assert f.chain_state.current is f.chain_state.rows[0] or f.chain_state.current.profile == A
    chain.edit_rows(lambda row: row.pop("lost_item", None) is not None)
    f.refresh_chain_rows()
    assert [r.lost for r in f.chain_state.rows] == ["", "", ""]
    f.chain_state = None
    f.refresh_chain_rows()                                                   # no chain going: nothing to do


# ---------------------------------------------------------------- the chain
def start(rows: list[chain.Row], later_: list[Any], showing: str = A) -> ChainFrame:
    chain.save(rows, "stay")
    f = ChainFrame(showing)
    for name in ("refresh_chain_rows", "lost_scheduler", "restore_lost", "lost_say_later"):
        setattr(f, name, types.MethodType(getattr(lostitems.LostItemsMixin, name), f))
    f.scheduler = None
    f.start_chain()
    go(later_)
    return f


def test_a_disabled_row_is_left_out_before_the_game_s_character_is_changed(later: list[Any]) -> None:  # noqa: F811
    f = start([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid", "plan:Mermaid")], later)
    ended(f, later, ended_by_itself=True)
    assert f.logged_out == []                                                # A stays in the game: nothing to log out for
    assert any("Bob is disabled, plan Mermaid was deleted - left out today" in text for text in f.said)
    assert any("These characters couldn't farm today: Bob" in text for text in f.said)
    assert f.started == [(7, ("plan", "Monkey"), A)]


def test_a_disabled_row_that_comes_first_is_left_out_without_starting_anything(later: list[Any]) -> None:  # noqa: F811
    f = start([chain.Row(A, "plan", "Monkey", "plan:Monkey"), chain.Row(B, "plan", "Mermaid")], later, showing=B)
    assert f.logged_out == [] and f.started == [(7, ("plan", "Mermaid"), B)]
    assert any("Hero is disabled, plan Monkey was deleted" in text for text in f.said)


def test_every_row_disabled_is_said_when_the_chain_starts(later: list[Any]) -> None:  # noqa: F811
    f = start([chain.Row(A, "plan", "Monkey", "plan:Monkey"), chain.Row(B, "plan", "Mermaid", "plan:Mermaid")], later)
    assert any("every row is disabled" in text for text in f.said) and f.started == [] and f.logged_out == []


def test_a_row_whose_plan_isn_t_there_has_nothing_to_run_before_anything_is_changed(later: list[Any]) -> None:  # noqa: F811
    f = start([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Gone")], later)
    ended(f, later, ended_by_itself=True)
    assert f.logged_out == [] and any("Bob has nothing to run" in text for text in f.said)


def test_an_autopilot_day_whose_plan_was_deleted_is_left_out_before_the_logout(later: list[Any]) -> None:  # noqa: F811
    settings.save_profile(B, {"autopilot_plan": "plan:Night", lostmark.DAY_KEY: "plan:Night"})
    f = start([chain.Row(A, "plan", "Monkey"), chain.Row(B, "autopilot")], later)
    ended(f, later, ended_by_itself=True)
    assert f.logged_out == [] and any("Bob is disabled, plan Night was deleted - left out today" in t for t in f.said)


def test_an_autopilot_day_with_nothing_to_run_and_no_mark_is_left_out_before_the_logout_too(later: list[Any]) -> None:  # noqa: F811
    settings.save_profile(B, {"autopilot_plan": "plan:Night"})               # deleted by an older version: no mark
    f = start([chain.Row(A, "plan", "Monkey"), chain.Row(B, "autopilot")], later)
    ended(f, later, ended_by_itself=True)
    assert f.logged_out == [] and any("Bob has nothing to run" in text for text in f.said)


def test_an_autopilot_day_written_as_a_script_still_runs(later: list[Any]) -> None:  # noqa: F811
    settings.save_profile(B, {"autopilot_plan": "plan:Night", "autopilot_how": "script"})
    write_script(autopilot.script_name(autopilot.DAY_SCRIPT, "Bob"), "farm map=1503\n")
    f = start([chain.Row(B, "autopilot")], later, showing=B)
    f.items.append(("script", autopilot.script_name(autopilot.DAY_SCRIPT, "Bob")))
    assert f.chain_row_off(chain.Row(B, "autopilot")) is None


def test_a_row_disabled_while_the_chain_goes_is_left_out_and_one_enabled_again_is_taken(later: list[Any]) -> None:  # noqa: F811
    f = start([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid")], later)
    chain.edit_rows(lambda row: row.update({"lost_item": "plan:Mermaid"}) is None if row["profile"] == B else False)
    f.refresh_chain_rows()
    ended(f, later, ended_by_itself=True)
    assert f.logged_out == [] and any("Bob is disabled" in text for text in f.said)


def test_a_row_enabled_again_while_the_chain_goes_is_taken(later: list[Any]) -> None:  # noqa: F811
    f = start([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid", "plan:Mermaid")], later)
    chain.edit_rows(lambda row: row.pop("lost_item", None) is not None)       # the plan was made again meanwhile
    f.refresh_chain_rows()
    ended(f, later, ended_by_itself=True)
    assert f.logged_out == [(7, A)]                                          # B's turn: A is logged out first


def test_a_chain_step_looks_for_a_plan_made_again_but_leaves_the_lists_alone(later: list[Any]) -> None:  # noqa: F811
    """What a step asks is only whether something was enabled again: the Plans and Bot lists are not rebuilt (and
    the player's choice in them not reset) at every step of a chain that has something disabled."""
    f = start([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid")], later)
    looks: list[int] = []
    rebuilt: list[int] = []
    f.lost_pending = True
    f.restore_lost = lambda start=False: looks.append(1) or False            # nothing was made again
    f.fill_runs = lambda select=None: rebuilt.append(1)
    ended(f, later, ended_by_itself=True)
    assert looks and rebuilt == []


def test_a_chain_step_rebuilds_the_lists_only_when_something_was_enabled_again(later: list[Any]) -> None:  # noqa: F811
    f = start([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid")], later)
    rebuilt: list[int] = []
    f.lost_pending = True
    f.restore_lost = lambda start=False: True                                # a plan was made again meanwhile
    f.fill_runs = lambda select=None: rebuilt.append(1)
    ended(f, later, ended_by_itself=True)
    assert rebuilt                                                           # (so that the rows see the plan there)


def test_a_chain_step_does_not_look_at_all_when_nothing_is_disabled(later: list[Any]) -> None:  # noqa: F811
    f = start([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid")], later)

    def never(start: bool = False) -> bool:
        raise AssertionError("looked at the files for nothing")
    f.restore_lost = never
    ended(f, later, ended_by_itself=True)
    assert f.lost_pending is False


# ---------------------------------------------------------------- fill_runs
def test_fill_runs_asks_for_what_was_disabled_to_be_enabled_again() -> None:
    class Control:
        def Set(self, items: Any) -> None: ...
        def SetSelection(self, i: int) -> None: ...
        def GetSelection(self) -> int:
            return 0

    class Stand:
        s: dict[str, Any] = {}
        restored = 0

        def __init__(self) -> None:
            self.what, self.plan_list = Control(), Control()

        def item_label(self, item: Any) -> str:
            return item[1]

        def show_summary(self) -> None: ...

        def restore_lost(self) -> None:
            self.restored += 1
    make_plan("Night")
    f = Stand()
    runs.RunsMixin.fill_runs(f)                                              # type: ignore[arg-type]
    assert f.restored == 1 and f.items == [("plan", "Night")]                # type: ignore[attr-defined]


# ---------------------------------------------------------------- Run, Disabled items
def disabled_dialog(window: Any, sched: schedule.Scheduler | None) -> disabled.DisabledDialog:
    return disabled.DisabledDialog(window, sched, lambda: LATER)


def test_the_list_says_one_sentence_per_item_and_the_buttons_follow_the_selection(
        window: Any, boxes: list[tuple[str, str]]) -> None:
    make_plan("Night")
    write_script("Morning", "keyboard_profile 'Nobody'\n")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    add(sched, "plan:Night")
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")
    lost.disable("plan", "Night", refs, sched, NOW)
    with disabled_dialog(window, sched) as d:
        lines = [d.list.GetString(i) for i in range(d.list.GetCount())]
        assert lines[0] == ("Disabled: the schedule of Hero, every day at 06:30 - plan Night was deleted. "
                            "Repair it in Run, Schedules.")
        assert lines[1].startswith("Disabled: the character chain, the row of Hero - plan Night was deleted.")
        assert lines[2] == ("Not disabled: the script Morning names keyboard profile Nobody, which no character has.")
        assert d.remaining == 2
        d.list.SetSelection(0)
        d.sync()
        assert [b.IsEnabled() for b in (d.enable_btn, d.choose_btn, d.open_btn, d.keep_btn)] == [True] * 4
        d.list.SetSelection(1)                                               # a chain row can't be "kept off"
        d.sync()
        assert [b.IsEnabled() for b in (d.enable_btn, d.choose_btn, d.open_btn, d.keep_btn)] == [True, True, True, False]
        d.list.SetSelection(2)                                               # a script isn't disabled: nothing to enable
        d.sync()
        assert [b.IsEnabled() for b in (d.enable_btn, d.choose_btn, d.open_btn, d.keep_btn)] == [False, False, True, False]


def test_an_autopilot_day_can_not_be_kept_disabled_and_stays_in_the_list_as_disabled(
        window: Any, boxes: list[tuple[str, str]], spoken: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    """A day has no switch of its own: kept "off" it would come back as "Not disabled" in the second group, though
    its daily start is off, and the list had just promised to stop showing it."""
    make_plan("Night")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    day = add(sched, "plan:Night")["id"]
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night", "autopilot_schedule": day})
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")
    lost.disable("plan", "Night", refs, sched, NOW)
    with disabled_dialog(window, sched) as d:
        assert [(e.where, e.group) for e in d.entries] == [(uses.AUTOPILOT, 1)] and d.remaining == 1
        d.list.SetSelection(0)
        d.sync()
        assert [b.IsEnabled() for b in (d.enable_btn, d.choose_btn, d.open_btn, d.keep_btn)] == [True, True, True, False]
        press(monkeypatch, d, d.list, wx.WXK_DELETE)                         # (Delete keeps disabled elsewhere)
        assert spoken == ["Keep disabled can't be used now."] and boxes == []
        d.fill()
        assert [(e.where, e.group) for e in d.entries] == [(uses.AUTOPILOT, 1)]
        assert "To drop the day, choose something else to farm with there." in d.list.GetString(0)
    assert settings.load_profile(HERO)[lostmark.DAY_KEY] == "plan:Night" and not got(sched, day)["enabled"]


def test_an_empty_list_says_so(window: Any) -> None:
    with disabled_dialog(window, schedule.Scheduler(schedule.SCHEDULES)) as d:
        assert d.list.GetCount() == 1 and d.entries == [] and d.remaining == 0
        assert d.list.GetString(0) == "Nothing is disabled, and nothing names something that is missing."
        assert not any(b.IsEnabled() for b in (d.enable_btn, d.choose_btn, d.open_btn, d.keep_btn))


def test_enable_again_needs_what_it_named_and_says_what_is_missing(window: Any, boxes: list[tuple[str, str]],
                                                                     spoken: list[str]) -> None:
    make_plan("Night")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = add(sched, "plan:Night")["id"]
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")
    lost.disable("plan", "Night", refs, sched, NOW)
    with disabled_dialog(window, sched) as d:
        d.enable()
        assert boxes == [("error", "plan Night doesn't exist yet: make it again with the same name, or choose another "
                                   "one.")] and not got(sched, sid)["enabled"]
        make_plan("Night")
        d.enable()
        assert got(sched, sid)["enabled"] is True and spoken == [
            "Enabled again: 1 schedule. What they named is there again: plan Night."]
        assert d.entries == []                                                # the row left the list
        spoken.clear()
        d.enable()                                                            # (nothing is selected any more)
        assert spoken == ["Enable again can't be used now."]


def test_enter_enables_and_delete_keeps_it_off_after_a_question(window: Any, boxes: list[tuple[str, str]],
                                                                  spoken: list[str],
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    make_plan("Night")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = add(sched, "plan:Night")["id"]
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")
    lost.disable("plan", "Night", refs, sched, NOW)
    with disabled_dialog(window, sched) as d:
        press(monkeypatch, d, d.list, wx.WXK_DELETE)
        assert [kind for kind, _t in boxes] == ["ask_warning"] and "stays off" in boxes[0][1]
        assert schedule.LOST not in got(sched, sid) and not got(sched, sid)["enabled"] and d.entries == []
        # the window says what it says about it (nothing, here), and the list's key doesn't add "Removed: ...":
        # the item was not removed, it was kept off
        assert spoken == []


def test_enter_in_the_list_enables_the_item_again_and_the_menu_has_the_four_buttons(
        window: Any, boxes: list[tuple[str, str]], spoken: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    make_plan("Night")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = add(sched, "plan:Night")["id"]
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")
    lost.disable("plan", "Night", refs, sched, NOW)
    with disabled_dialog(window, sched) as d:
        assert d.gestures.labels() == ["&Enable again", "Choose &another...", "&Open where it is set", "&Keep disabled"]
        menus = menu_of(monkeypatch)
        d.list.GetEventHandler().ProcessEvent(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, d.list.GetId(), wx.DefaultPosition))
        assert [(label.split("\t")[0], on) for label, _handler, on in menus[0]] == [
            ("&Enable again", True), ("Choose &another...", True), ("&Open where it is set", True),
            ("&Keep disabled", True)]
        assert [label.split("\t")[1] for label, _h, _on in menus[0] if "\t" in label] == ["Enter", "Delete"]
        press(monkeypatch, d, d.list, wx.WXK_RETURN)                         # (nothing it named is there yet)
        assert boxes == [("error", "plan Night doesn't exist yet: make it again with the same name, or choose "
                                   "another one.")] and not got(sched, sid)["enabled"] and spoken == []
        make_plan("Night")
        press(monkeypatch, d, d.list, wx.WXK_RETURN)
        assert got(sched, sid)["enabled"] is True and d.entries == []
        assert spoken == ["Enabled again: 1 schedule. What they named is there again: plan Night."]
        spoken.clear()
        # nothing is left to enable: Enter says so and is not the window's
        assert not press(monkeypatch, d, d.list, wx.WXK_RETURN).GetSkipped()
        assert spoken == ["Enable again can't be used now."]


def test_enter_on_an_item_that_is_not_disabled_says_it_cannot_be_enabled(
        window: Any, boxes: list[tuple[str, str]], spoken: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    sched = schedule.Scheduler(schedule.SCHEDULES)
    add(sched, "plan:Gone")                                                  # on, and naming what isn't there
    with disabled_dialog(window, sched) as d:
        assert [e.group for e in d.entries] == [2]
        press(monkeypatch, d, d.list, wx.WXK_RETURN)
        assert spoken == ["Enable again can't be used now."] and boxes == []
        spoken.clear()
        press(monkeypatch, d, d.list, wx.WXK_DELETE)                         # (a schedule that is on has no mark to keep)
        assert spoken == ["Keep disabled can't be used now."] and boxes == []


def test_choosing_another_points_the_item_there(window: Any, boxes: list[tuple[str, str]], spoken: list[str],
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    make_plan("Night")
    make_plan("Dawn")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = add(sched, "plan:Night")["id"]
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")
    lost.disable("plan", "Night", refs, sched, NOW)

    class Picker:
        shown: list[list[str]] = []

        def __init__(self, _parent: Any, _message: str, _title: str, choices: list[str]) -> None:
            Picker.shown.append(choices)

        def ShowModal(self) -> int:
            return wx.ID_OK

        def GetSelection(self) -> int:
            return 0

        def Destroy(self) -> None: ...
    monkeypatch.setattr(wx, "SingleChoiceDialog", Picker)
    with disabled_dialog(window, sched) as d:
        d.choose()
    assert Picker.shown == [["Dawn"]]
    assert got(sched, sid)["item"] == "plan:Dawn" and got(sched, sid)["enabled"] is True
    assert spoken == ["Enabled again: 1 schedule. What they named is there again: plan Dawn."]


def test_choosing_another_with_nothing_to_choose_says_so(window: Any, boxes: list[tuple[str, str]]) -> None:
    sched = schedule.Scheduler(schedule.SCHEDULES)
    add(sched, "plan:Gone")
    with disabled_dialog(window, sched) as d:
        d.choose()
    assert boxes == [("error", "There is no plan to choose yet.")]


def test_open_where_it_is_set_hands_the_item_to_the_window_that_opened_the_list(window: Any) -> None:
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = add(sched, "plan:Gone")["id"]
    with disabled_dialog(window, sched) as d:
        ended_with: list[int] = []
        d.EndModal = ended_with.append                                       # type: ignore[method-assign]
        d.open_place()
        assert ended_with == [wx.ID_OK] and d.go is not None and d.go.owner == sid


def test_the_window_that_opened_the_list_opens_the_place_of_each_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    f = MainStandIn(None)
    opened: list[str] = []
    f.open_schedules = lambda: opened.append("schedules")                    # type: ignore[method-assign]
    f.open_chain = lambda: opened.append("chain")                            # type: ignore[method-assign]
    f.open_autopilot = lambda: opened.append("autopilot")                    # type: ignore[method-assign]
    from unclefarmer.gui.mainparts import editing
    monkeypatch.setattr(editing, "active_profile", lambda owner: HERO)
    for where, owner in ((uses.SCHEDULE, "x"), (uses.CHAIN, HERO), (uses.AUTOPILOT, HERO)):
        f.open_place_of(lost.Entry(1, where, owner, "plan:Night", "", ""))
    assert opened == ["schedules", "chain", "autopilot"]
    f.open_place_of(lost.Entry(1, uses.AUTOPILOT, BOB, "plan:Night", "", ""))        # another character is in the game
    assert opened[-1] == "autopilot" and "Log Bob in on the selected game first" in f.said[-1][0]


# ---------------------------------------------------------------- repairing by editing
def test_a_schedule_pointed_at_something_that_is_there_is_enabled_with_it(window: Any, spoken: list[str]) -> None:
    make_plan("Night")
    make_plan("Dawn")
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = add(sched, "plan:Night")["id"]
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")
    lost.disable("plan", "Night", refs, sched, NOW)
    items = [("plan", "Dawn")]
    with gui_schedules.EditScheduleDialog(window, items, lambda i: i[1], [HERO], lambda: LATER, got(sched, sid)) as d:
        assert d.lost == "plan:Night" and not d.enabled.GetValue() and d.what.GetSelection() == 1
        assert "no longer exists" in d.what.GetString(1)
        d.time.SetValue("07:45")                                              # only the time: it stays off, still marked
        assert d.read()["enabled"] is False
        sched.update(sid, d.read(), LATER)
        assert got(sched, sid)[schedule.LOST] == "plan:Night" and got(sched, sid)["time"] == "07:45"
        d.on_action()                                                         # still on the missing one: nothing ticked
        assert not d.enabled.GetValue() and spoken == []
        d.what.SetSelection(0)
        d.on_action()                                                         # ... pointed at one that is there
        assert d.enabled.GetValue() and spoken == ["Turned on is ticked: it names something that is there."]
        sched.update(sid, d.read(), LATER)
    assert got(sched, sid)["enabled"] and got(sched, sid)["item"] == "plan:Dawn" and schedule.LOST not in got(sched, sid)


def test_a_schedule_that_is_off_for_another_reason_has_nothing_to_repair(window: Any) -> None:
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = add(sched, "plan:Night")["id"]
    sched.set_enabled(sid, False, NOW)
    with gui_schedules.EditScheduleDialog(window, [("plan", "Night")], lambda i: i[1], [HERO], lambda: LATER,
                                          got(sched, sid)) as d:
        assert d.lost == ""


def test_a_step_pointed_at_something_that_is_there_is_enabled_with_it(window: Any, spoken: list[str]) -> None:
    write_script("Errands")
    row = triggers.step("script:Chores", 3, False, True, "script:Chores")
    with gui_triggers.StepEditor(window, row) as d:
        assert d.lost == "script:Chores" and not d.enabled.GetValue() and d.missing == "script:Chores"
        d.delay.SetValue("7")
        kept = d.read()                                                       # the delay is saved, it is still off
        assert kept["enabled"] is False and kept[lostmark.KEY] == "script:Chores" and kept["delay"] == 7.0
        d.on_action()
        assert not d.enabled.GetValue() and spoken == []
        d.action.SetSelection(d.actions.index("script:Errands"))
        d.on_action()
        assert d.enabled.GetValue() and spoken == ["Enabled is ticked: it names something that is there."]
        repaired = d.read()
        assert repaired["enabled"] is True and lostmark.KEY not in repaired and repaired["action"] == "script:Errands"
        d.enabled.SetValue(False)                                             # left off on purpose, pointed elsewhere
        assert lostmark.KEY not in d.read()


def test_a_step_that_is_still_on_a_missing_script_cannot_be_saved_as_before(window: Any,
                                                                             boxes: list[tuple[str, str]]) -> None:
    with gui_triggers.StepEditor(window, triggers.step("script:Gone")) as d:
        with pytest.raises(ValueError):
            d.read()
        assert d.lost == ""


def test_the_list_of_steps_says_why_a_step_is_off_and_clears_the_mark_when_it_is_turned_on(window: Any) -> None:
    cfg = {"steps": [triggers.step("script:Chores", 0, False, False, "script:Chores"), triggers.step("restock")]}
    e = gui_triggers.SequenceEditor(window, cfg)
    assert e.list.GetString(0) == "1. script Chores — Disabled: script Chores was deleted; delay 0.0 s; must succeed: No"
    assert e.list.GetString(1).endswith("— Enabled; delay 0.0 s; must succeed: No")
    e.list.SetSelection(0)
    e.toggle()
    assert e.rows[0]["enabled"] is True and lostmark.KEY not in e.rows[0]
    e.toggle()
    assert e.rows[0]["enabled"] is False and lostmark.KEY not in e.rows[0]      # off again by the player: theirs
    assert e.value()["steps"][0] == triggers.step("script:Chores", 0, False, False)
    assert e.list.GetString(0).endswith("— Disabled; delay 0.0 s; must succeed: No")


def autopilot_dialog(window: Any, items: list[tuple[str, str]]) -> gui_autopilot.AutopilotDialog:
    d = gui_autopilot.AutopilotDialog(window, HERO, items, "plan:Monkey")
    d.EndModal = lambda code: None                                            # type: ignore[method-assign]
    return d


def test_the_autopilot_window_asks_for_a_plan_instead_of_picking_one(window: Any,
                                                                       boxes: list[tuple[str, str]]) -> None:
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night", lostmark.DAY_KEY: "plan:Night",
                                 "autopilot_start": "daily"})
    items = [("plan", "Dawn"), ("plan", "Monkey")]
    d = autopilot_dialog(window, items)
    try:
        assert d.lost == "plan:Night" and d.plan.GetSelection() == 0         # not the last run's plan, not the first
        assert d.plan.GetString(0) == "(choose a plan: plan Night was deleted)" and d.chosen() is None
        assert d.gather() is None
        assert boxes == [("error", "Choose a plan: the one this day farmed with was deleted.")]
        d.plan.SetSelection(2)
        assert d.chosen() == ("plan", "Monkey")
        d.done(wx.ID_OK)
    finally:
        d.Destroy()
    saved = settings.load_profile(HERO)
    assert saved["autopilot_plan"] == "plan:Monkey" and lostmark.DAY_KEY not in saved


def test_the_autopilot_window_saves_the_best_map_choice_without_a_plan_and_repairs_the_day(
        window: Any, boxes: list[tuple[str, str]]) -> None:
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night", lostmark.DAY_KEY: "plan:Night"})
    d = autopilot_dialog(window, [])
    try:
        d.farm.SetSelection(autopilot.FARMS.index("best"))
        d.done(wx.ID_OK)
    finally:
        d.Destroy()
    assert boxes == [] and lostmark.DAY_KEY not in settings.load_profile(HERO)


def test_the_autopilot_window_of_a_day_with_no_mark_is_what_it_was(window: Any) -> None:
    settings.save_profile(HERO, {"autopilot_plan": "plan:Monkey"})
    d = autopilot_dialog(window, [("plan", "Dawn"), ("plan", "Monkey")])
    try:
        assert d.lost == "" and d.plan.GetSelection() == 1 and d.chosen() == ("plan", "Monkey")
        assert d.plan.GetCount() == 2
    finally:
        d.Destroy()


def test_the_autopilot_window_of_a_day_whose_plan_is_not_there_asks_for_one_too(window: Any,
                                                                                boxes: list[tuple[str, str]]) -> None:
    """No mark (an older version left it, or the plan was deleted by hand): the window must not offer the last
    run's plan, or the first, and keep it on Save."""
    settings.save_profile(HERO, {"autopilot_plan": "plan:Gone"})
    d = autopilot_dialog(window, [("plan", "Wolves"), ("plan", "Monkey")])
    try:
        assert d.lost == "" and d.missing == "plan:Gone" and d.plan.GetSelection() == 0
        assert d.plan.GetString(0) == "(choose a plan: plan Gone doesn't exist)" and d.plan.GetCount() == 3
        assert d.chosen() is None and d.gather() is None
        assert boxes == [("error", "Choose a plan: the one this day farmed with doesn't exist.")]
        d.plan.SetSelection(2)
        assert d.chosen() == ("plan", "Monkey")
        d.done(wx.ID_OK)
    finally:
        d.Destroy()
    assert settings.load_profile(HERO)["autopilot_plan"] == "plan:Monkey"


def test_the_autopilot_window_of_a_day_whose_plan_differs_only_in_case_starts_on_that_plan(window: Any) -> None:
    settings.save_profile(HERO, {"autopilot_plan": "plan:night"})
    d = autopilot_dialog(window, [("plan", "Dawn"), ("plan", "Night")])
    try:
        assert d.lost == "" and d.missing == "" and d.plan.GetCount() == 2
        assert d.plan.GetSelection() == 1 and d.chosen() == ("plan", "Night")
    finally:
        d.Destroy()


def test_the_autopilot_window_of_a_day_on_the_best_map_does_not_ask_for_a_plan(window: Any,
                                                                               boxes: list[tuple[str, str]]) -> None:
    settings.save_profile(HERO, {"autopilot_plan": "plan:Gone", "autopilot_farm": "best"})
    d = autopilot_dialog(window, [("plan", "Dawn")])
    try:
        assert d.missing == "" and d.plan.GetCount() == 1
        d.done(wx.ID_OK)
    finally:
        d.Destroy()
    assert boxes == [] and settings.load_profile(HERO)["autopilot_farm"] == "best"


def test_a_chain_row_says_why_it_is_off_and_changing_it_keeps_its_place(window: Any,
                                                                          boxes: list[tuple[str, str]]) -> None:
    rows = [chain.Row(HERO, "plan", "Night", "plan:Night"), chain.Row(BOB, "plan", "Dawn")]
    assert gui_chain.row_label(rows[0], False) == "Hero: plan Night (disabled: plan Night was deleted)"
    assert gui_chain.row_label(rows[0], True).endswith("(done today)")
    d = gui_chain.AddRowDialog(window, [HERO, BOB], ["Dawn"], [BOB], rows[0])
    d.EndModal = lambda code: None                                            # type: ignore[method-assign]
    try:
        assert d.GetTitle() == "Change what a character does"
        assert d.who.GetSelection() == 0 and d.what.GetSelection() == 0
        assert d.what.GetString(0) == "(choose: plan Night was deleted)"       # never on another answer by itself
        d.on_ok(None)                                                          # type: ignore[arg-type]
        assert d.row is None and boxes == [("error", "Choose what it does: the plan it had was deleted.")]
        d.what.SetSelection(3)
        assert d.what.GetString(3) == "Plan Dawn"
        d.on_ok(None)                                                          # type: ignore[arg-type]
        assert d.row == chain.Row(HERO, "plan", "Dawn")
    finally:
        d.Destroy()
    plain = gui_chain.AddRowDialog(window, [HERO], ["Dawn"], [], chain.Row(HERO, "plan", "Dawn"))
    try:
        assert plain.what.GetSelection() == 2 and plain.what.GetCount() == 3     # nothing deleted: no "choose"
    finally:
        plain.Destroy()


def test_a_row_whose_plan_is_not_there_starts_on_choose_too(window: Any, boxes: list[tuple[str, str]]) -> None:
    """A row an older version left (no mark), or whose plan was deleted by hand: Change... on it must not turn it
    into the Autopilot day by itself."""
    d = gui_chain.AddRowDialog(window, [HERO, BOB], ["Dawn"], [BOB], chain.Row(HERO, "plan", "Gone"))
    d.EndModal = lambda code: None                                            # type: ignore[method-assign]
    try:
        assert d.what.GetSelection() == 0 and d.what.GetCount() == 4
        assert d.what.GetString(0) == "(choose: plan Gone doesn't exist)"
        d.on_ok(None)                                                          # type: ignore[arg-type]
        assert d.row is None and boxes == [("error", "Choose what it does: the plan it had doesn't exist.")]
        d.what.SetSelection(3)
        d.on_ok(None)                                                          # type: ignore[arg-type]
        assert d.row == chain.Row(HERO, "plan", "Dawn")
    finally:
        d.Destroy()


def test_a_row_whose_plan_differs_only_in_case_starts_on_that_plan(window: Any) -> None:
    d = gui_chain.AddRowDialog(window, [HERO], ["Dawn"], [], chain.Row(HERO, "plan", "dawn"))
    d.EndModal = lambda code: None                                            # type: ignore[method-assign]
    try:
        assert d.what.GetCount() == 3 and d.what.GetSelection() == 2 and d.what.GetString(2) == "Plan Dawn"
        d.on_ok(None)                                                          # type: ignore[arg-type]
        assert d.row == chain.Row(HERO, "plan", "Dawn")                        # (saved as the plan is called)
    finally:
        d.Destroy()


def test_the_other_rows_start_on_their_own_answer(window: Any) -> None:
    for row, at in ((chain.Row(HERO, "autopilot"), 0), (chain.Row(HERO, "gather"), 1)):
        d = gui_chain.AddRowDialog(window, [HERO], ["Dawn"], [], row)
        try:
            assert d.what.GetSelection() == at and d.what.GetCount() == 3
        finally:
            d.Destroy()


def test_the_chain_list_says_that_a_plan_is_not_there(window: Any) -> None:
    gone = chain.Row(HERO, "plan", "Gone")
    assert gui_chain.row_label(gone, False, ["Dawn"]) == "Hero: plan Gone (the plan doesn't exist)"
    assert gui_chain.row_label(gone, True, []).endswith("(the plan doesn't exist) (done today)")
    assert gui_chain.row_label(gone, False) == "Hero: plan Gone"                       # plans not known: nothing said
    assert gui_chain.row_label(chain.Row(HERO, "plan", "dawn"), False, ["Dawn"]) == "Hero: plan dawn"
    marked = chain.Row(HERO, "plan", "Night", "plan:Night")
    assert gui_chain.row_label(marked, False, []) == "Hero: plan Night (disabled: plan Night was deleted)"
    assert gui_chain.row_label(chain.Row(HERO, "gather"), False, []) == "Hero: Gathering"
    chain.save([gone, chain.Row(BOB, "plan", "Dawn")], "stay")
    with gui_chain.ChainDialog(window, [HERO, BOB], ["Dawn"]) as d:
        assert d.list.GetString(0).endswith("(the plan doesn't exist)") and d.list.GetString(1) == "Bob: plan Dawn"


def test_the_chain_window_changes_a_row_in_place(window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    chain.save([chain.Row(HERO, "plan", "Night", "plan:Night"), chain.Row(BOB, "plan", "Dawn")], "stay")
    seen: list[Any] = []

    class Fake:
        row = chain.Row(HERO, "gather")

        def __init__(self, _parent: Any, characters: Any, plans_: Any, taken: Any, current: Any) -> None:
            seen.append((list(characters), list(plans_), list(taken), current))

        def __enter__(self) -> Fake:
            return self

        def __exit__(self, *a: object) -> None: ...

        def ShowModal(self) -> int:
            return wx.ID_OK
    monkeypatch.setattr(gui_chain, "AddRowDialog", Fake)
    with gui_chain.ChainDialog(window, [BOB], ["Dawn"]) as d:
        assert d.list.GetString(0).endswith("(disabled: plan Night was deleted)")
        d.list.SetSelection(0)
        d.on_change()
        assert d.rows == [chain.Row(HERO, "gather"), chain.Row(BOB, "plan", "Dawn")]   # in its place, no mark
        assert seen[0][0] == [BOB, HERO] and seen[0][2] == [BOB]                       # (its own character stays known)
        d.EndModal = lambda code: None                                        # type: ignore[method-assign]
        assert d.save()
    assert [r.lost for r in chain.load()[0]] == ["", ""]


def test_saving_the_chain_window_keeps_the_marks_of_rows_nobody_touched(window: Any) -> None:
    chain.save([chain.Row(HERO, "plan", "Night", "plan:Night"), chain.Row(BOB, "plan", "Dawn")], "close")
    with gui_chain.ChainDialog(window, [HERO, BOB], ["Dawn"]) as d:
        assert d.save()
    assert [r.lost for r in chain.load()[0]] == ["plan:Night", ""] and chain.load()[1] == "close"


# ---------------------------------------------------------------- the keyboard window
def keyboard_setup() -> dict[str, Any]:
    mine = keyboard.Profile(phrases={1: "x"}).model_dump(mode="json")
    keyboard.store(HERO, "character", "Mounts", mine)
    settings.save_profile(HERO, dict(settings.load_profile(HERO), trigger_sequences={"before": {"steps": [
        step_row(keyboard.ACTION_PREFIX + "Mounts", deterministic=True)]}}))
    return mine


def test_deleting_a_keyboard_profile_hands_what_names_it_to_the_main_window(monkeypatch: pytest.MonkeyPatch,
                                                                              boxes: list[tuple[str, str]]) -> None:
    keyboard_setup()
    handed: list[tuple[str, str, int]] = []
    with gui_keyboard.KeyboardDialog(None, HERO, 42, lambda kind, name, refs, parent: handed.append(
            (kind, name, len(refs)))) as dialog:
        dialog._load("character", "Mounts")
        dialog._delete(wx.CommandEvent())
    assert handed == [("keyboard", "Mounts", 1)] and keyboard.find(settings.load_profile(HERO), "Mounts") is None
    assert [kind for kind, _t in boxes] == ["ask_warning"] and "These will be disabled, not deleted" in boxes[0][1]
    assert "stops the run when it fails" in boxes[0][1]                      # the step was set to stop the run


def test_without_a_main_window_the_keyboard_window_disables_and_says_it_itself(boxes: list[tuple[str, str]]) -> None:
    keyboard_setup()
    with gui_keyboard.KeyboardDialog(None, HERO, 42) as dialog:
        dialog._load("character", "Mounts")
        dialog._delete(wx.CommandEvent())
    steps = settings.load_profile(HERO)["trigger_sequences"]["before"]["steps"]
    assert steps[0]["enabled"] is False and steps[0][lostmark.KEY] == "keyboard:Mounts"
    assert boxes[-1][0] == "warn" and boxes[-1][1].startswith("Deleted keyboard profile Mounts. Disabled, not deleted: "
                                                              "1 Before or After list step.")


def test_a_profile_moved_to_another_scope_disables_what_the_others_lose(boxes: list[tuple[str, str]]) -> None:
    mine = keyboard.Profile(phrases={1: "x"}).model_dump(mode="json")
    keyboard.store(HERO, "class", "Mounts", mine, "Hunter")
    name = keyboard.ACTION_PREFIX + "Mounts"
    for key in (HERO, "Cy"):
        settings.save_profile(key, {"scan": {"class": "Hunter"}, "trigger_sequences": {"before": {"steps": [step_row(name)]}}})
    saved: list[int] = []
    handed: list[str] = []
    with gui_keyboard.KeyboardDialog(None, HERO, 42, lambda kind, n, refs, parent: handed.append(n),
                                     lambda: saved.append(1)) as dialog:
        dialog._load("class", "Mounts")
        dialog.scope.SetSelection(keyboard.SCOPES.index("character"))
        dialog.profile_name.SetValue("Mounts")
        dialog._save(wx.CommandEvent())
    assert handed == ["Mounts"] and saved == [1]                             # said for Cy, and the save is announced
    found = keyboard.find(settings.load_profile(HERO), "Mounts")
    assert found is not None and found[0] == "character"
    # a move that nobody loses says nothing, and asks nothing
    handed.clear()
    boxes.clear()
    with gui_keyboard.KeyboardDialog(None, HERO, 42, lambda kind, n, refs, parent: handed.append(n)) as dialog:
        dialog._load("character", "Mounts")
        dialog.scope.SetSelection(keyboard.SCOPES.index("all"))
        dialog._save(wx.CommandEvent())
    assert handed == [] and boxes == []


def moving_setup() -> None:
    """Hero's class shares Mounts; Hero and Cy each have a Before step that names it."""
    mine = keyboard.Profile(phrases={1: "x"}).model_dump(mode="json")
    keyboard.store(HERO, "class", "Mounts", mine, "Hunter")
    for key in (HERO, "Cy"):
        settings.save_profile(key, {"scan": {"class": "Hunter"}, "trigger_sequences": {"before": {"steps": [
            step_row(keyboard.ACTION_PREFIX + "Mounts", deterministic=True)]}}})


def move_to_character(handed: Any = None) -> None:
    with gui_keyboard.KeyboardDialog(None, HERO, 42, handed) as dialog:
        dialog._load("class", "Mounts")
        dialog.scope.SetSelection(keyboard.SCOPES.index("character"))
        dialog.profile_name.SetValue("Mounts")
        dialog._save(wx.CommandEvent())


def test_a_move_asks_first_naming_who_loses_the_profile_and_the_box_says_it_was_moved(
        boxes: list[tuple[str, str]]) -> None:
    moving_setup()
    move_to_character()                                  # (no main window: the dialog says it itself)
    asked = boxes[0]
    assert asked[0] == "ask_warning"
    assert asked[1].startswith("Move keyboard profile Mounts (shared with every Hunter)? It will be saved as: "
                               "This character only.\n\nThese will be disabled, not deleted:\n")
    assert "the Before farming list of Cy" in asked[1] and "the Before farming list of Hero" not in asked[1]
    assert "stops the run when it fails" in asked[1]
    told = boxes[-1]
    assert told[0] == "warn" and told[1].startswith(
        "Moved keyboard profile Mounts: some characters don't find it any more. Disabled, not deleted: "
        "1 Before or After list step.")
    assert "Deleted" not in told[1]
    cy = settings.load_profile("Cy")["trigger_sequences"]["before"]["steps"][0]
    assert cy["enabled"] is False and cy[lostmark.KEY] == "keyboard:Mounts"
    assert settings.load_profile(HERO)["trigger_sequences"]["before"]["steps"][0]["enabled"] is True
    # the list and the log say what it was, never that it was only "deleted"
    entry = next(e for e in lost.entries(None, LATER) if e.owner == "Cy")
    assert "keyboard profile Mounts was deleted or moved away" in entry.line


def test_declining_a_move_saves_nothing_and_disables_nothing(monkeypatch: pytest.MonkeyPatch,
                                                              boxes: list[tuple[str, str]]) -> None:
    moving_setup()
    monkeypatch.setattr(gui_keyboard, "ask_warning", lambda _p, text, _t=None: boxes.append(("ask_warning", text)) or False)
    handed: list[str] = []
    move_to_character(lambda kind, n, refs, parent: handed.append(n))
    assert [kind for kind, _t in boxes] == ["ask_warning"] and handed == []
    found = keyboard.find(settings.load_profile(HERO), "Mounts")
    assert found is not None and found[0] == "class"                          # still where it was
    assert settings.load_profile("Cy")["trigger_sequences"]["before"]["steps"][0]["enabled"] is True


# ---------------------------------------------------------------- carrying on
def test_a_run_to_carry_on_whose_plan_was_deleted_is_said_not_forgotten_in_silence(
        monkeypatch: pytest.MonkeyPatch) -> None:
    cleared: list[str] = []
    monkeypatch.setattr(resume, "pending", lambda: [("Hero", {"item": "plan:Night"}), ("Bob", {"item": "plan:Dawn"})])
    monkeypatch.setattr(resume, "clear", cleared.append)

    class Stand:
        items = [("plan", "Dawn")]
        said: list[str] = []

        def say(self, text: str, *a: Any, **k: Any) -> None:
            self.said.append(text)

        def item_label(self, item: Any) -> str:
            return "Plan " + item[1]
    f = Stand()
    rows = carryon.CarryOnMixin.carry_on_rows(f)                            # type: ignore[arg-type]
    assert [key for key, _row, _item in rows] == ["Bob"] and cleared == ["Hero"]
    assert f.said == ["Plan Night for Hero won't carry on: its plan isn't there any more."]


def test_a_lost_game_whose_plan_was_deleted_is_said_and_one_that_never_got_going_is_not(
        monkeypatch: pytest.MonkeyPatch) -> None:
    class Stand:
        destroyed = False
        items: list[tuple[str, str]] = []
        killing_games: set[int] = set()
        s: dict[str, Any] = {"restart_lost_games": True}
        said: list[str] = []

        def say(self, text: str, *a: Any, **k: Any) -> None:
            self.said.append(text)

        def item_label(self, item: Any) -> str:
            return "Plan " + item[1]

    def run(**more: Any) -> Any:
        base = dict(game_lost=True, app_closing=False, pid=7, profile=HERO, kind="plan", title="Night", script=object(),
                    resume_row=None, login_refused=0, stop_event=types.SimpleNamespace(is_set=lambda: False),
                    keeps_place=lambda: True, chain_gathering=lambda: False)
        return types.SimpleNamespace(**{**base, **more})
    f = Stand()
    carryon.CarryOnMixin.revive(f, run())                                    # type: ignore[arg-type]
    assert f.said == ["Plan Night for Hero won't carry on: its plan isn't there any more."]
    f.said.clear()
    f.items = [("plan", "Night")]
    carryon.CarryOnMixin.revive(f, run(script=None, resume_row=None))        # type: ignore[arg-type]
    assert f.said == []                                                      # it never got going: nothing to say
