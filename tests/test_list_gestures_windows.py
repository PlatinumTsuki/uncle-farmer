# pyright: reportPrivateUsage=false
"""The common list keys in the real windows: what each list does with Enter, Delete, F2, Ctrl+N, Alt+Up and
Down, Alt+Left and Right, Ctrl+Space and the menu (unclefarmer/gui/listgestures.py), with the windows'
own handlers behind them; that every list control of every window has them or a reason not to; that the
data of the rows a key doesn't touch comes out as it went in."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alt_letters import ASSERTION, built, windows
from gesture_tools import listen, menu_of, press, texts

wx = pytest.importorskip("wx")

from conftest import returning  # noqa: E402
from unclefarmer import schedule, settings  # noqa: E402
from unclefarmer.engine import chain, plan as plans, triggers  # noqa: E402
from unclefarmer.gui import listgestures  # noqa: E402

SIDE_BY_SIDE = ("Shards", "Other items")


@pytest.fixture
def top() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    try:
        frame = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield frame
    frame.Destroy()
    app.ProcessPendingEvents()


def asked(monkeypatch: pytest.MonkeyPatch, answer: int, notes: list[str] | None = None) -> list[str]:
    """Message boxes are not shown: every question (Yes or No) is answered with `answer` (wx.YES or wx.NO) and
    kept; what the other boxes (errors, infos) say is put in `notes`."""
    questions: list[str] = []

    def box(message: str, caption: str = "", style: int = 0, parent: Any = None, *_a: Any, **_k: Any) -> int:
        if style & wx.YES_NO:
            questions.append(message)
            return answer
        if notes is not None:
            notes.append(message)
        return wx.OK
    monkeypatch.setattr(wx, "MessageBox", box)
    return questions


# ---------------------------------------------------------------------------------------- the farming plan
def plan_with_spots(*names: int) -> dict[str, Any]:
    spots = [dict(plans.new_step(m), legacy=m) for m in names]            # a key of an older version too
    return dict(plans.PLAN_DEFAULTS, name="Plan", spots=spots, end={"how": "start"})


def test_the_spots_list_has_the_keys_and_says_what_it_did(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.plan import PlanDialog
    nvda = listen(monkeypatch)
    d = PlanDialog(top, plan_with_spots(5281, 5361, 5282), returning(None))
    try:
        d.steps.SetSelection(1)
        before = copy.deepcopy(d.plan["spots"])
        press(monkeypatch, d, d.steps, wx.WXK_DOWN, alt=True)
        assert [s["legacy"] for s in d.plan["spots"]] == [5281, 5282, 5361] and d.steps.GetSelection() == 2
        assert nvda.said[-1].startswith("Moved to place 3 of 3: 3. ")
        assert d.plan["spots"][0] == before[0] and d.plan["spots"][1] == before[2]       # the other spots untouched, key for key
        press(monkeypatch, d, d.steps, wx.WXK_DELETE)
        assert [s["legacy"] for s in d.plan["spots"]] == [5281, 5282] and d.steps.GetSelection() == 1
        assert nvda.said[-1].startswith("Removed: 3. ") and d.plan["spots"][0] == before[0]
        press(monkeypatch, d, d.steps, wx.WXK_DOWN, alt=True)
        assert nvda.said[-1] == "Move down can't be used now."
    finally:
        d.Destroy()


def test_enter_on_a_spot_edits_it_and_on_none_says_so_instead_of_pressing_save(
        top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import plan as plan_gui
    nvda = listen(monkeypatch)
    opened: list[dict[str, Any]] = []

    class Spot:
        def __init__(self, parent: Any, step: dict[str, Any], *_a: Any) -> None:
            opened.append(step)
            self.step = dict(step, minutes=9)

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *_a: Any) -> None:
            pass

        def ShowModal(self) -> int:
            return wx.ID_OK
    monkeypatch.setattr(plan_gui, "StepDialog", Spot)
    d = plan_gui.PlanDialog(top, plan_with_spots(5281, 5361), returning(None))
    try:
        d.steps.SetSelection(1)
        event = press(monkeypatch, d, d.steps, wx.WXK_NUMPAD_ENTER)
        assert not event.GetSkipped() and len(opened) == 1 and opened[0]["legacy"] == 5361
        assert d.plan["spots"][1]["minutes"] == 9 and d.plan["spots"][1]["legacy"] == 5361
        d.plan["spots"].clear()
        d.refresh()
        event = press(monkeypatch, d, d.steps, wx.WXK_RETURN)
        assert not event.GetSkipped() and len(opened) == 1 and nvda.said[-1] == "Edit can't be used now."
        press(monkeypatch, d, d.steps, ord("N"), ctrl=True)               # a new spot, the same as the Add button
        assert len(opened) == 2 and len(d.plan["spots"]) == 1
    finally:
        d.Destroy()


# ---------------------------------------------------------------------------------------- the main window's list
@pytest.fixture
def frame(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """The real main window, with no hotkey taken from the desktop and no game."""
    from alt_letters import close_main_window, open_main_window
    app = wx.GetApp() or wx.App(False)
    try:
        window = open_main_window(monkeypatch, tmp_path)
    except ASSERTION as e:
        pytest.skip("no windows here: %s" % e)
    yield window
    close_main_window(window)
    app.ProcessPendingEvents()


def test_the_plans_list_keys_reach_the_handlers_the_menu_uses(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    calls: list[str] = []
    for name in ("edit_selected", "delete_selected", "new_plan"):
        monkeypatch.setattr(frame, name, lambda name=name: calls.append(name))
    frame.items = [("plan", "Wolves"), ("script", "Boar")]
    frame.plan_list.Set(["Wolves", "Boar (script)"])
    frame.plan_list.SetSelection(1)
    frame.nb.SetSelection(1)
    press(monkeypatch, frame, frame.plan_list, wx.WXK_RETURN)
    press(monkeypatch, frame, frame.plan_list, wx.WXK_DELETE)
    press(monkeypatch, frame, frame.plan_list, wx.WXK_NUMPAD_DELETE)
    assert calls == ["edit_selected", "delete_selected", "delete_selected"]
    assert nvda.said == []                                     # (the handler's own words are the handler's)
    frame.plan_list.Set([])
    frame.items = []
    calls.clear()
    event = press(monkeypatch, frame, frame.plan_list, wx.WXK_RETURN)
    assert calls == ["new_plan"] and not event.GetSkipped()    # Enter on no plan has always made one
    press(monkeypatch, frame, frame.plan_list, wx.WXK_DELETE)
    assert calls == ["new_plan"] and nvda.said == ["Delete can't be used now."]


def test_the_plans_menu_shows_the_keys_the_player_chose_when_it_opens(frame: Any,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import shortcuts
    menus = menu_of(monkeypatch)
    frame.items = [("plan", "Wolves")]
    frame.plan_list.Set(["Wolves"])
    frame.plan_list.SetSelection(0)
    ctx = wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition)
    frame.plan_gestures.on_menu(ctx)
    first = {label.split("\t")[0]: (label.split("\t") + [""])[1] for label, _h, _on in menus[0]}
    assert first["&Edit"] == "Ctrl+E" and first["D&uplicate"] == "Ctrl+D" and first["&New plan"] == "Ctrl+N"
    assert first["&Delete"] == "Delete" and first["&Import"] == ""
    table = shortcuts.defaults()
    table["plans_edit"] = shortcuts.Shortcut("F6", shortcuts.IN_APP)
    table["plans_duplicate"] = shortcuts.Shortcut("", shortcuts.IN_APP)
    table["plans_new"] = shortcuts.Shortcut("Ctrl+Shift+J", shortcuts.IN_APP)
    frame.apply_shortcuts(table)                                  # the window takes the change at once
    frame.plan_gestures.on_menu(ctx)
    second = {label.split("\t")[0]: (label.split("\t") + [""])[1] for label, _h, _on in menus[1]}
    assert second["&Edit"] == "F6" and second["D&uplicate"] == "" and second["&New plan"] == "Ctrl+Shift+J"
    labels = [label.split("\t")[0] for label, _h, _on in menus[1]]
    assert labels == ["&Run selected", "&Edit", "D&uplicate", "E&xport", "&Delete", "&New plan", "New &script", "&Import",
                      "Set as favorite &1", "Set as favorite &2", "Set as favorite &3"]


def test_the_plans_menu_greys_what_cannot_be_used_and_the_keys_say_so(frame: Any,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    menus = menu_of(monkeypatch)
    ctx = wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition)
    frame.items = []
    frame.plan_list.Set([])
    frame.plan_gestures.on_menu(ctx)                              # nothing to choose: only the ways to make one
    assert {label.split("\t")[0]: on for label, _h, on in menus[0]} == {
        "&Run selected": False, "&Edit": False, "D&uplicate": False, "E&xport": False, "&Delete": False,
        "&New plan": True, "New &script": True, "&Import": True, "Set as favorite &1": False, "Set as favorite &2": False,
        "Set as favorite &3": False}
    frame.items = [("script", "Boar")]
    frame.plan_list.Set(["Boar (script)"])
    frame.plan_list.SetSelection(0)
    frame.plan_gestures.on_menu(ctx)
    assert {label.split("\t")[0]: on for label, _h, on in menus[1]}["D&uplicate"] is False       # a script: no duplicate
    assert {label.split("\t")[0]: on for label, _h, on in menus[1]}["&Edit"] is True


def minutes_of(frame: Any) -> str:
    """Which plan the summary beside the Plans list describes: the minutes it stops after (each plan has its own)."""
    return frame.summary.GetValue().split("after ")[-1].split(" ")[0]


def test_after_a_plan_is_deleted_the_summary_describes_the_plan_the_list_is_on(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Delete refills the list (and shows the first plan's summary), then the list is put back on the next plan:
    the summary box has to follow, or it describes one plan while the list, and the next Enter or Delete,
    are on another."""
    nvda = listen(monkeypatch)
    questions = asked(monkeypatch, wx.YES)
    for n, name in enumerate(("A", "B", "C", "D"), start=1):
        plans.save(dict(plans.PLAN_DEFAULTS, name=name, spots=[plans.new_step(5281)], stop_after_minutes=11 * n))
    frame.fill_runs()
    frame.nb.SetSelection(1)
    frame.plan_list.SetSelection(2)
    frame.show_summary()
    assert texts(frame.plan_list) == ["A", "B", "C", "D"] and minutes_of(frame) == "33"
    press(monkeypatch, frame, frame.plan_list, wx.WXK_DELETE)
    assert questions == ["Delete C? This can't be undone."] and nvda.said == ["Removed: C."]
    assert texts(frame.plan_list) == ["A", "B", "D"]
    assert frame.plan_list.GetSelection() == 2 and minutes_of(frame) == "44"       # on D, and the summary says D
    press(monkeypatch, frame, frame.plan_list, wx.WXK_DELETE)                       # the last row: the one before it
    assert frame.plan_list.GetSelection() == 1 and minutes_of(frame) == "22"
    questions.clear()
    asked(monkeypatch, wx.NO)
    press(monkeypatch, frame, frame.plan_list, wx.WXK_DELETE)                       # a No changes nothing
    assert frame.plan_list.GetSelection() == 1 and minutes_of(frame) == "22" and texts(frame.plan_list) == ["A", "B"]
    asked(monkeypatch, wx.YES)
    press(monkeypatch, frame, frame.plan_list, wx.WXK_DELETE)
    press(monkeypatch, frame, frame.plan_list, wx.WXK_DELETE)
    assert texts(frame.plan_list) == [] and frame.summary.GetValue() == "No plans yet. Press New plan to make one."
    assert nvda.said[-1] == "Removed: A. The list is empty."


def test_a_deletion_that_a_box_reports_is_not_said_removed_as_well(frame: Any, tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """A plan that something still names is deleted with a box that says what was disabled (and the screen reader
    reads it as it opens): the key doesn't add "Removed: ..." to it. A plan nothing names has no box, so the key
    says it."""
    nvda = listen(monkeypatch)
    notes: list[str] = []
    asked(monkeypatch, wx.YES, notes)
    monkeypatch.setattr(chain, "CHAIN_FILE", str(tmp_path / "chain.json"))
    for name in ("A", "B"):
        plans.save(dict(plans.PLAN_DEFAULTS, name=name, spots=[plans.new_step(5281)]))
    chain.save([chain.Row("Hero\x1fS1\x1f1", "plan", "B")], "stay")
    frame.fill_runs()
    frame.nb.SetSelection(1)
    frame.plan_list.SetSelection(1)
    frame.show_summary()
    assert texts(frame.plan_list) == ["A", "B"]
    press(monkeypatch, frame, frame.plan_list, wx.WXK_DELETE)
    assert notes and "Deleted plan B." in notes[-1] and "Disabled, not deleted" in notes[-1]
    assert texts(frame.plan_list) == ["A"] and nvda.said == []
    press(monkeypatch, frame, frame.plan_list, wx.WXK_DELETE)
    assert texts(frame.plan_list) == [] and nvda.said == ["Removed: A. The list is empty."]


def test_the_menus_delete_and_a_right_click_keep_the_summary_with_the_chosen_plan_too(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from gesture_tools import choose_in_menu
    listen(monkeypatch)
    asked(monkeypatch, wx.YES)
    for n, name in enumerate(("A", "B", "C"), start=1):
        plans.save(dict(plans.PLAN_DEFAULTS, name=name, spots=[plans.new_step(5281)], stop_after_minutes=11 * n))
    frame.fill_runs()
    frame.nb.SetSelection(1)
    frame.plan_list.SetSelection(1)
    frame.show_summary()
    choose_in_menu(frame.plan_list, monkeypatch, "Delete")
    assert texts(frame.plan_list) == ["A", "C"] and frame.plan_list.GetSelection() == 1 and minutes_of(frame) == "33"
    def first_plan(point: Any) -> int:
        return 0
    monkeypatch.setattr(frame.plan_gestures.rows, "hit", first_plan)               # a right click on the first plan
    menu_of(monkeypatch)
    frame.plan_gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, frame.plan_list.GetId(), wx.Point(3, 3)))
    assert frame.plan_list.GetSelection() == 0 and minutes_of(frame) == "11"


# ---------------------------------------------------------------------------------------- the Before and After lists
def test_a_gesture_never_rebuilds_the_other_rows(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.triggers import SequenceEditor
    listen(monkeypatch)
    old = [dict(triggers.step("restock", 0, True, False), unknown="kept"), triggers.step("clean_bag", 7, False, True),
           dict(triggers.step("store_items", 3, True, True), also=[1, 2])]
    e = SequenceEditor(top, {"steps": copy.deepcopy(old)})
    e.list.SetSelection(0)
    press(monkeypatch, top, e.list, wx.WXK_SPACE, ctrl=True)           # turn the first off: only its flag changes
    assert e.rows[0] == dict(old[0], enabled=False) and e.rows[1:] == old[1:]
    press(monkeypatch, top, e.list, wx.WXK_DOWN, alt=True)
    assert e.rows == [old[1], dict(old[0], enabled=False), old[2]]
    press(monkeypatch, top, e.list, wx.WXK_DELETE)
    assert e.rows == [old[1], old[2]]
    assert e.value() == {"steps": [old[1], old[2]]}


def test_a_toggle_that_changes_nothing_says_nothing_and_a_toggle_says_the_state(
        top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.triggers import SequenceEditor
    nvda = listen(monkeypatch)
    e = SequenceEditor(top, {"steps": [triggers.step("restock", 0, True, False)]})
    press(monkeypatch, top, e.list, wx.WXK_SPACE, ctrl=True)
    press(monkeypatch, top, e.list, wx.WXK_SPACE, ctrl=True)
    assert [s.split(":")[0] for s in nvda.said] == ["Turned off", "Turned on"]
    assert "Disabled" in nvda.said[0] and "Enabled" in nvda.said[1]


# ---------------------------------------------------------------------------------------- the schedules
@pytest.fixture
def schedules_window(top: Any, tmp_path: Path) -> Iterator[tuple[Any, schedule.Scheduler]]:
    import datetime as dt
    from unclefarmer.gui import schedules
    sch = schedule.Scheduler(str(tmp_path / "schedules.json"))
    now = dt.datetime(2026, 1, 1, 12)
    for item in ("plan:Wolves", "plan:Boar"):
        sch.add({"item": item, "character": "Hero", "repeat": schedule.DAILY, "time": "13:00", "enabled": True,
                 "date": "", "days": []}, now)
    window = schedules.SchedulesDialog(top, sch, [("plan", "Wolves"), ("plan", "Boar")], lambda item: item[1],
                                       ["Hero"], lambda: now)
    yield window, sch
    window.Destroy()


def test_schedules_delete_asks_and_a_no_changes_nothing(schedules_window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    window, sch = schedules_window
    nvda = listen(monkeypatch)
    questions = asked(monkeypatch, wx.NO)
    press(monkeypatch, window, window.list, wx.WXK_DELETE)
    assert len(questions) == 1 and "Wolves" in questions[0] and len(sch.items) == 2 and nvda.said == []
    assert window.list.GetItemCount() == 2


def test_schedules_delete_yes_removes_says_it_and_keeps_the_place(schedules_window: Any,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    window, sch = schedules_window
    nvda = listen(monkeypatch)
    asked(monkeypatch, wx.YES)
    listgestures.select_row(window.list, 0)
    press(monkeypatch, window, window.list, wx.WXK_DELETE)
    assert [s["item"] for s in sch.items] == ["plan:Boar"] and texts(window.list) == ["Boar"]
    assert listgestures.first_selected(window.list) == 0
    assert len(nvda.said) == 1 and nvda.said[0].startswith("Removed: Wolves, Hero, ")
    assert nvda.said[0].endswith(", on.")                          # the row is read as it was, its last cell the state


def test_a_schedule_that_could_not_be_saved_is_not_said_removed(schedules_window: Any,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    window, sch = schedules_window
    nvda = listen(monkeypatch)
    asked(monkeypatch, wx.YES)
    errors: list[str] = []
    def into_errors(parent: Any, message: str, *_a: Any) -> None:
        errors.append(message)
    monkeypatch.setattr("unclefarmer.gui.schedules.error", into_errors)

    def fail() -> None:
        raise OSError("disk full")
    monkeypatch.setattr(sch, "save", fail)
    listgestures.select_row(window.list, 0)
    press(monkeypatch, window, window.list, wx.WXK_DELETE)
    assert errors and "disk full" in errors[0]
    assert not any(line.startswith("Removed") for line in nvda.said)


def test_schedules_ctrl_space_turns_on_or_off_and_plain_space_still_edits(schedules_window: Any,
                                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    window, sch = schedules_window
    nvda = listen(monkeypatch)
    opened: list[int] = []
    monkeypatch.setattr(window, "edit", lambda: opened.append(1))
    listgestures.select_row(window.list, 0)
    press(monkeypatch, window, window.list, wx.WXK_SPACE, ctrl=True)
    assert sch.items[0]["enabled"] is False and nvda.said[-1].startswith("Turned off: Wolves, Hero")
    assert opened == []                                           # the key did not also open the editor
    press(monkeypatch, window, window.list, wx.WXK_SPACE, ctrl=True)
    assert sch.items[0]["enabled"] is True and nvda.said[-1].startswith("Turned on: Wolves")
    assert press(monkeypatch, window, window.list, wx.WXK_SPACE).GetSkipped()      # a typed space is the list's


def test_schedules_add_without_a_plan_says_it_cannot(top: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import datetime as dt
    from unclefarmer.gui import schedules
    nvda = listen(monkeypatch)
    sch = schedule.Scheduler(str(tmp_path / "none.json"))
    window = schedules.SchedulesDialog(top, sch, [], lambda item: item[1], ["Hero"], lambda: dt.datetime(2026, 1, 1))
    try:
        menus = menu_of(monkeypatch)
        press(monkeypatch, window, window.list, ord("N"), ctrl=True)
        assert nvda.said == ["Add can't be used now."]
        window.gestures[0].on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
        assert menus == [] and nvda.said[-1] == "The list is empty."        # nothing to do: no dead menu
    finally:
        window.Destroy()


def test_each_schedules_tab_has_its_own_keys(schedules_window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    window, sch = schedules_window
    listen(monkeypatch)
    assert len(window.gestures) == 3 and len({id(g) for g in window.gestures}) == 3
    window.nb.SetSelection(1)                                     # the Tools tab has none: Delete says it cannot
    nvda = listen(monkeypatch)
    press(monkeypatch, window, window.lists[1], wx.WXK_DELETE)
    assert nvda.said == ["Delete can't be used now."] and len(sch.items) == 2


# ---------------------------------------------------------------------------------------- every list of every window
TRIGGERS = ["&Add...", "&Edit...", "Enable/&disable", "Move &up", "Move do&wn", "&Remove"]
SHARDS = {"Throw away": ["Move to kee&p", "Move to sto&rehouse", "Move to se&ll"],
          "Keep": ["Move to throw a&way", "Move to sto&rehouse", "Move to se&ll"],
          "Store": ["Move to throw a&way", "Move to kee&p", "Move to se&ll"],
          "Sell": ["Move to throw a&way", "Move to kee&p", "Move to sto&rehouse"]}
ITEMS = {"Keep": ["Move to st&orehouse", "Move to se&ll", "Move to thro&w away"],
         "Store": ["Move to kee&p", "Move to se&ll", "Move to thro&w away"],
         "Sell": ["Move to kee&p", "Move to st&orehouse", "Move to thro&w away"],
         "Throw away": ["Move to kee&p", "Move to st&orehouse", "Move to se&ll"]}
TURRETS = ["&Add...", "Move u&p", "Move do&wn", "&Remove"]
TARGETS = ["&Add...", "Pair with a t&urret...", "Fire even when &occupied (on or off)", "Move u&p", "Move do&wn", "&Remove"]

# window -> its lists with a menu: (the list's name, the entries of its menu), in any order
MENUS: dict[str, list[tuple[str, list[str]]]] = {
    "autopilot": [("Actions in execution order", TRIGGERS)] * 2,
    "bag manager": ([(name, labels) for name, labels in SHARDS.items()]
                    + [(name, ["&Add an item..."] + labels) for name, labels in ITEMS.items()]
                    + [("Supplies (ticked ones are refilled)", ["&Add a supply...", "&Remove"])]),
    "chain": [("Characters, in order", ["A&dd...", "Chan&ge...", "Move &up", "Move do&wn", "&Remove"])],
    "disabled items": [("Items", ["&Enable again", "Choose &another...", "&Open where it is set", "&Keep disabled"])],
    "filter manager": [("Hidden messages and matching filters", ["&Restore selected message"]),
                       ("Filters", ["&Add new filter...", "&Edit filter...", "E&nable/disable filter", "&Delete filter"])],
    "gathering": [("Gangs, in order (the bot goes to each in turn)",
                   ["Add a gang by &name...", "Add our &own gang", "Move &up", "Move &down", "&Remove"]),
                  ("Your places", ["&Add where I stand", "Re&name...", "Re&move"])],
    "keyboard": [("Key bindings", ["&Edit binding..."])] * 3
    + [("Key bindings", ["&Edit binding...", "Toggle p&reparation"])],
    "silencer": [("Sounds", ["&Add", "Re&name", "Move to &Mute List", "&Remove"]),
                 ("Muted Sounds", ["&Add", "Re&name", "Move to &Sounds List", "&Remove"])],
    "character": [("Pets (ticked ones come out, first ready one first)", ["Move &up", "Move &down"])]
    + [("Actions in execution order", TRIGGERS)] * 2,
    "advanced": [("Keys the bot presses", ["&Change key...", "&Read keys from the game"])],
    "daily chores": [("Highlands where this character is the turret administrator", TURRETS),
                     ("Players never to shoot (allies)", TURRETS),
                     ("Targets, tried in order", TARGETS),
                     ("Fallback highlands, tried in order when no target can be hit (no limit)",
                      ["&Add...", "Fire even when &occupied (on or off)", "Move u&p", "Move do&wn", "&Remove"])],
    "craft equipment": [("To craft, top to bottom", ["A&dd to the list", "Change the &number", "Move &up", "Move do&wn",
                                                     "Remo&ve", "Empty the l&ist"])],
    "plan": [("Farming spots", ["&Add...", "&Edit...", "Move &up", "Move do&wn", "&Remove"])],
    "shortcuts": [("Shortcuts", ["&Press the keys...", "Default for &this one", "&All the defaults", "&Open the file",
                                 "&Read the file again"])],
    "schedules": [("Schedules", ["&Add...", "&Edit...", "Turn on or o&ff", "S&kip this time", "&History...",
                                 "&Delete"])] * 3,
    "market": [("Items for sale (Enter searches)", ["&Search", "Remem&ber this item", "Search my &whole list",
                                                    "&Delete from my list"])],
}

# list controls that have no common keys, with why: (window, the list's name) -> the reason
NOT_EDITED: dict[tuple[str, str], str] = {
    ("copy from", "What to copy"): "a list of check boxes: Space ticks, nothing is added, moved or removed",
    ("walk to", "Dungeon"): "a choice of one entry: Enter chooses it (the window's default button)",
    ("walk to", "Map"): "a choice of one entry: Enter chooses it (the window's default button)",
    ("character", "Talents to farm with"): "check boxes for what the scan found: Space ticks",
    ("character", "Usual talents"): "check boxes for what the scan found: Space ticks",
    ("character", "Medals to farm with"): "check boxes for what the scan found: Space ticks",
    ("character", "Usual medals"): "check boxes for what the scan found: Space ticks",
    ("advanced", "Skills"): "the chosen skill fills the choices below the list: nothing to edit in the list",
    ("gem maker", "Colours (none ticked: all of them)"): "check boxes: Space ticks",
    ("gem breaker", "Gems to break"): "check boxes of what the bag holds: Space ticks",
    ("enhancer", "Equipment to enhance"): "check boxes of what the bag holds: Space ticks",
    ("craft equipment", "Prices kept"): "only shows the prices; Set that price (0 takes one off) is how they change",
    ("craft equipment", "Throw away the pieces of these grades as they come"): "check boxes: Space ticks",
    ("craft equipment", "End a line as soon as one of these grades comes (a normal recipe makes any grade)"):
        "check boxes: Space ticks",
    ("farming spot", "Map"): "a choice of one entry: Enter chooses it (the window's default button)",
    ("buy collection", "Items to buy (the market's collections)"): "check boxes: Space ticks",
    ("market", "Results (Space ticks a lot to buy)"): "a list of lots to tick for a buy: Space ticks",
    ("chat", "Messages"): "messages to read: Enter plays a voice message, the menu has Reply and Add to filter list",
    ("chat", "People"): "people to read: their own keys and menu",
    ("main window", "Games"): "its Delete closes the game (Shift+Delete at once), its menu is the game's own",
}

WINDOWS_WITH_LISTS = sorted(set(MENUS) | {window for window, _name in NOT_EDITED if window != "main window"})


def list_controls(window: Any) -> list[Any]:
    found: list[Any] = []
    for child in window.GetChildren():
        if isinstance(child, (wx.ListBox, wx.ListCtrl)):
            found.append(child)
        found.extend(list_controls(child))
    return found


def test_the_names_of_the_windows_are_the_windows_there_are(top: Any) -> None:
    assert set(WINDOWS_WITH_LISTS) <= set(windows(top))


@pytest.mark.parametrize("name", WINDOWS_WITH_LISTS)
def test_every_list_control_has_the_common_keys_or_a_reason_not_to(top: Any, monkeypatch: pytest.MonkeyPatch,
                                                                   name: str) -> None:
    """A new list in a window can't be added without its keys and menu, or a line in NOT_EDITED saying why:
    and the menu of each is the one its window means (what its buttons do is in it)."""
    try:
        window = built(windows(top)[name])
    except ASSERTION as e:
        pytest.skip("no windows here: %s" % e)
    try:
        menus: list[tuple[str, list[str]]] = []
        for control in list_controls(window):
            gestures = listgestures.gestures_of(control)
            label = control.GetName()
            if gestures is None:
                assert (name, label) in NOT_EDITED, "%s: the list %r has no common keys and no reason" % (name, label)
            else:
                assert (name, label) not in NOT_EDITED, "%s: %r has the keys, take it off NOT_EDITED" % (name, label)
                menus.append((label, gestures.labels()))
        assert sorted((n, tuple(m)) for n, m in menus) == sorted((n, tuple(m)) for n, m in MENUS.get(name, []))
    finally:
        window.Destroy()
        wx.SafeYield()


def test_every_window_that_has_a_list_is_one_the_guard_looks_at(top: Any) -> None:
    """The guard above looks at the windows named in MENUS and NOT_EDITED: a new window with a list (the Disabled
    items window was one) has to be named in one of them, or its lists would have no keys and nobody would
    notice."""
    unknown: dict[str, list[str]] = {}
    for name, make in windows(top).items():
        try:
            window = built(make)
        except ASSERTION as e:
            pytest.skip("no windows here: %s" % e)
        try:
            names = [control.GetName() for control in list_controls(window)]
            if names and name not in WINDOWS_WITH_LISTS:
                unknown[name] = names
        finally:
            window.Destroy()
            wx.SafeYield()
    assert not unknown, "windows with lists the guard doesn't know: %s" % unknown


def test_every_window_lets_go_of_its_lists_however_it_is_destroyed(top: Any) -> None:
    """The common keys let go of a window's lists on its own destroy event: a destroy handler of the window that
    keeps the event (the filter manager's timer stop did) hid it from them."""
    checked: set[str] = set()
    kept: list[str] = []
    for name in windows(top):
        try:
            window = built(windows(top)[name])
        except ASSERTION as e:
            pytest.skip("no windows here: %s" % e)
        if not listgestures.lists_in(window):
            window.Destroy()
            continue
        checked.add(name)
        router = listgestures.router_of(window)
        window.Destroy()
        wx.GetApp().Yield(True)
        if router.lists:
            kept.append("%s, by its own Destroy()" % name)
        parent = wx.Frame(None)
        router = listgestures.router_of(built(windows(parent)[name]))
        parent.Destroy()
        wx.GetApp().Yield(True)
        if router.lists:
            kept.append("%s, with its parent" % name)
    assert {"filter manager", "silencer"} <= checked
    assert not kept, "lists still held after their window went: %s" % "; ".join(kept)


def test_the_exclusions_are_all_still_lists_of_their_windows(top: Any) -> None:
    """A reason for a list that is gone is a note that lies: every line of NOT_EDITED names a list control the
    window still has."""
    for name in sorted({w for w, _n in NOT_EDITED if w != "main window"}):
        try:
            window = built(windows(top)[name])
        except ASSERTION as e:
            pytest.skip("no windows here: %s" % e)
        try:
            names = {c.GetName() for c in list_controls(window)}
            assert {n for w, n in NOT_EDITED if w == name} <= names, name
        finally:
            window.Destroy()
            wx.SafeYield()


def test_the_main_windows_lists(frame: Any) -> None:
    names = {}
    for control in list_controls(frame):
        names[control.GetName()] = listgestures.gestures_of(control) is not None
    assert names == {"Games": False, "Plans and scripts": True}
    assert ("main window", "Games") in NOT_EDITED


# ---------------------------------------------------------------------------------------- the plan, opened and saved
def test_a_plan_opened_and_saved_without_a_key_keeps_its_spots_as_they_were(top: Any) -> None:
    from unclefarmer.gui.plan import PlanDialog
    old = plan_with_spots(5281, 5361)
    d = PlanDialog(top, copy.deepcopy(old), returning(None))
    try:
        saved = d.collect()
        assert saved is not None and saved["spots"] == old["spots"]
    finally:
        d.Destroy()


# ---------------------------------------------------------------------------------------- gathering
def gathering_window(top: Any, game: Any = None) -> Any:
    from unclefarmer.gui.gathering import GatheringDialog
    return GatheringDialog(top, "Hero", game or returning(None))


def test_the_gangs_list_moves_removes_and_leaves_enter_to_the_window(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    d = gathering_window(top)
    try:
        d.gangs[:] = ["", "Alpha", "Beta"]
        d.fill_gangs(1)
        press(monkeypatch, d, d.gang_list, wx.WXK_DOWN, alt=True)
        assert d.gangs == ["", "Beta", "Alpha"] and nvda.said[-1] == "Moved to place 3 of 3: Alpha."
        press(monkeypatch, d, d.gang_list, wx.WXK_DELETE)
        assert d.gangs == ["", "Beta"] and d.gang_list.GetSelection() == 1 and nvda.said[-1] == "Removed: Alpha."
        press(monkeypatch, d, d.gang_list, wx.WXK_UP, alt=True)
        press(monkeypatch, d, d.gang_list, wx.WXK_UP, alt=True)
        assert d.gangs == ["Beta", ""] and nvda.said[-1] == "Move up can't be used now."
        assert press(monkeypatch, d, d.gang_list, wx.WXK_RETURN).GetSkipped()           # nothing to edit: not taken
        adds: list[str] = []
        monkeypatch.setattr(d, "on_add_gang", lambda: adds.append("by name"))
        monkeypatch.setattr(d, "on_add_own", lambda: adds.append("own"))
        press(monkeypatch, d, d.gang_list, ord("N"), ctrl=True)
        assert adds == ["by name"]
        menus = menu_of(monkeypatch)
        d.gang_gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
        entry = {label.split("\t")[0]: (handler, on) for label, handler, on in menus[0]}
        assert entry["Add our &own gang"][1] is True                      # it needs no gang chosen
        entry["Add our &own gang"][0](wx.CommandEvent())
        assert adds == ["by name", "own"]
    finally:
        d.Destroy()


def test_the_places_list_renames_with_enter_and_f2_and_removes_without_touching_the_others(
        top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    d = gathering_window(top)
    try:
        first = {"skill": "Fishing", "map": 5281, "x": 3, "y": 4, "name": "Pond", "learned": 1}
        second = {"skill": "Fishing", "map": 5282, "x": 5, "y": 6}
        d.own[:] = [dict(first), dict(second)]
        d.fill_places()
        renamed: list[int] = []
        monkeypatch.setattr(d, "on_rename", lambda: renamed.append(d.list.GetSelection()))
        d.list.SetSelection(1)
        press(monkeypatch, d, d.list, wx.WXK_RETURN)
        press(monkeypatch, d, d.list, wx.WXK_F2)
        assert renamed == [1, 1]
        press(monkeypatch, d, d.list, wx.WXK_DELETE)
        assert d.own == [first] and d.list.GetSelection() == 0 and nvda.said[-1].startswith("Removed: ")
        press(monkeypatch, d, d.list, wx.WXK_DELETE)
        assert d.own == [] and nvda.said[-1].endswith("The list is empty.")
        press(monkeypatch, d, d.list, wx.WXK_F2)
        assert nvda.said[-1] == "Rename can't be used now."
    finally:
        d.Destroy()


def test_add_where_i_stand_by_key_shows_the_same_error_as_the_button(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.plan import NOT_SEEN
    listen(monkeypatch)
    notes: list[str] = []
    asked(monkeypatch, wx.YES, notes)
    d = gathering_window(top)                       # no game to read
    try:
        press(monkeypatch, d, d.list, ord("N"), ctrl=True)
        assert notes == [NOT_SEEN] and d.own == []
    finally:
        d.Destroy()


# ---------------------------------------------------------------------------------------- the turret lists
def test_the_four_turret_lists_each_take_their_own_keys(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import turretfire
    from unclefarmer.gui.chores import ChoresDialog
    nvda = listen(monkeypatch)
    d = ChoresDialog(top, "Hero")
    try:
        d.turrets.items[:] = [80, 67]
        d.turrets.fill(0)
        d.targets.items[:] = [turretfire.Target("Northwind", 7), turretfire.Target("Riverfolk", 12)]
        d.targets.fill(0)
        d.fallback.items[:] = [turretfire.Target("Wild", 3)]
        d.fallback.fill(0)
        d.fire.SetValue(True)                     # (the page is greyed while firing is unticked)
        d.sync_aim()
        assert not d.spare.list.IsEnabled() and d.targets.list.IsEnabled()        # aimed at other gangs: allies not used
        press(monkeypatch, d, d.targets.list, wx.WXK_SPACE, ctrl=True)           # fire even when occupied: on
        assert d.targets.items[0].occupied and not d.targets.items[1].occupied
        assert nvda.said[-1].startswith("Turned on: Northwind")
        press(monkeypatch, d, d.targets.list, wx.WXK_DOWN, alt=True)
        assert [t.gang for t in d.targets.items] == ["Riverfolk", "Northwind"] and d.turrets.items == [80, 67]
        press(monkeypatch, d, d.turrets.list, wx.WXK_DELETE)
        assert d.turrets.items == [67] and [t.gang for t in d.fallback.items] == ["Wild"]
        press(monkeypatch, d, d.fallback.list, wx.WXK_SPACE, ctrl=True)
        assert d.fallback.items[0].occupied
        press(monkeypatch, d, d.spare.list, wx.WXK_DELETE)                       # a list that is off does nothing
        assert nvda.said[-1] == "Remove can't be used now."
        press(monkeypatch, d, d.turrets.list, wx.WXK_SPACE, ctrl=True)           # a list with no on/off leaves the key
        assert press(monkeypatch, d, d.turrets.list, wx.WXK_SPACE, ctrl=True).GetSkipped()
    finally:
        d.Destroy()


def test_adding_the_same_target_twice_keeps_the_windows_own_message(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import turretfire
    from unclefarmer.gui import chores as chores_gui
    listen(monkeypatch)
    told: list[str] = []
    def into_told(parent: Any, message: str, *_a: Any) -> None:
        told.append(message)
    monkeypatch.setattr(chores_gui, "info", into_told)
    d = chores_gui.ChoresDialog(top, "Hero")
    try:
        d.targets.items[:] = [turretfire.Target("Northwind", 7)]
        d.targets.fill(0)
        d.targets.ask = lambda: turretfire.Target("Northwind", 7)
        d.fire.SetValue(True)                     # (the page is greyed while firing is unticked)
        d.sync_aim()
        press(monkeypatch, d, d.targets.list, ord("N"), ctrl=True)
        assert len(d.targets.items) == 1 and told == ["Northwind, highland 7 is in the list already."]
    finally:
        d.Destroy()


# ---------------------------------------------------------------------------------------- the character chain
def test_the_chain_list_has_the_keys_and_enter_changes_the_row_or_saves(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.chain import ChainDialog
    nvda = listen(monkeypatch)
    notes: list[str] = []
    asked(monkeypatch, wx.YES, notes)
    d = ChainDialog(top, [], ["Plan 1"])                  # no character the bot can log in
    changed: list[int] = []
    def on_change(_evt: object = None) -> None:                  # (the Change... button's handler)
        changed.append(d.list.GetSelection())
    monkeypatch.setattr(d, "on_change", on_change)
    try:
        a, b, c = chain.Row("Hero\x1fS1\x1f1", "plan", "Plan 1"), chain.Row("Bob\x1fS1\x1f2", "gather", ""), \
            chain.Row("Eve\x1fS1\x1f3", "autopilot", "")
        d.rows[:] = [a, b, c]
        d.show(1)
        press(monkeypatch, d, d.list, wx.WXK_UP, alt=True)
        assert d.rows == [b, a, c] and nvda.said[-1].startswith("Moved to place 1 of 3: ")
        press(monkeypatch, d, d.list, wx.WXK_DELETE)
        assert d.rows == [a, c] and d.list.GetSelection() == 0
        # Enter changes the chosen character, as the Change... button does (that is how a row whose plan was deleted
        # is repaired); with none chosen it is Save's, as it always was
        assert not press(monkeypatch, d, d.list, wx.WXK_RETURN).GetSkipped() and changed == [0]
        d.list.SetSelection(wx.NOT_FOUND)
        assert press(monkeypatch, d, d.list, wx.WXK_RETURN).GetSkipped() and changed == [0]
        press(monkeypatch, d, d.list, ord("N"), ctrl=True)
        assert notes and notes[0].startswith("No character can be logged in") and d.rows == [a, c]
    finally:
        d.Destroy()


def test_the_chain_menu_changes_a_row_like_the_button_does(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Change... is the button next to Add; its menu entry and Enter do what it does."""
    from unclefarmer.gui.chain import ChainDialog
    listen(monkeypatch)
    menus = menu_of(monkeypatch)
    d = ChainDialog(top, ["Hero\x1fS1\x1f1"], ["Plan 1"])
    try:
        d.rows[:] = [chain.Row("Hero\x1fS1\x1f1", "plan", "Plan 1")]
        d.show(0)
        d.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
        entries = {label.split("\t")[0]: (label, on) for label, _h, on in menus[0]}
        assert list(entries) == ["A&dd...", "Chan&ge...", "Move &up", "Move do&wn", "&Remove"]
        assert entries["Chan&ge..."] == ("Chan&ge...\tEnter", True) and entries["Move &up"][1] is False
    finally:
        d.Destroy()


# ---------------------------------------------------------------------------------------- craft equipment
@pytest.fixture
def craft(top: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    from unclefarmer.engine import craftgear as cg
    from unclefarmer.gui.craftgear import CraftGearDialog
    monkeypatch.setattr(cg, "LEARNED", str(tmp_path / "_learned_craft_recipes.json"))
    cg.reset_catalogue()
    p = settings.load_profile("Hero")
    p["craft_equipment"] = {"lines": [
        {"level": 30, "class": "Warrior", "piece": "fighter's Courage", "quality": "normal", "count": 2, "id": 84040,
         "note": "old"},
        {"level": 30, "class": "Warrior", "piece": "fighter's Courage", "quality": "rare", "count": 0, "id": 84041}]}
    settings.save_profile("Hero", p)
    d = CraftGearDialog(top, "Hero")
    yield d
    d.Destroy()


def test_the_craft_list_moves_removes_and_empties_by_key_and_menu(craft: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    d = craft
    nvda = listen(monkeypatch)
    first, second = copy.deepcopy(d.lines)
    d.list.SetSelection(1)
    press(monkeypatch, d, d.list, wx.WXK_UP, alt=True)
    assert d.lines == [second, first] and nvda.said[-1].startswith("Moved to place 1 of 2: Level 30 Warrior")
    press(monkeypatch, d, d.list, wx.WXK_DELETE)
    assert d.lines == [first] and nvda.said[-1].startswith("Removed: ")      # the line that was chosen: the one of zero
    menus = menu_of(monkeypatch)
    d.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
    enabled = {label.split("\t")[0]: on for label, _h, on in menus[0]}
    assert enabled["Empty the l&ist"] is True and enabled["Move &up"] is False
    questions = asked(monkeypatch, wx.NO)
    menus[0][-1][1](wx.CommandEvent())
    assert len(questions) == 1 and d.lines == [first]                 # the window's own question, answered No
    asked(monkeypatch, wx.YES)
    menus[0][-1][1](wx.CommandEvent())
    assert d.lines == []
    d.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
    assert {label.split("\t")[0]: on for label, _h, on in menus[1]}["Empty the l&ist"] is False


def test_a_craft_line_with_zero_pieces_is_read_as_it_is(craft: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    craft.list.SetSelection(1)
    press(monkeypatch, craft, craft.list, wx.WXK_DELETE)
    assert nvda.said[-1].startswith("Removed: Level 30 Warrior") and nvda.said[-1].count("as many as it can") == 1


# ---------------------------------------------------------------------------------------- chat filters
def filter_manager(top: Any, rules: list[Any]) -> Any:
    from unclefarmer.gui.chat_filters import FilterManager
    return FilterManager(top, rules, returning(None), lambda line: "", lambda saved: True)


def test_the_filter_list_edits_toggles_and_deletes_by_key(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import chat_filters as filters
    nvda = listen(monkeypatch)
    rules = [filters.make_filter("exact", "hello"), filters.make_filter("contains", "hell")]
    m = filter_manager(top, rules)
    try:
        edited: list[Any] = []
        def into_edited(rule: Any = None) -> None:
            edited.append(rule)
        monkeypatch.setattr(m, "edit", into_edited)
        m.list.SetSelection(1)
        press(monkeypatch, m, m.list, wx.WXK_RETURN)
        press(monkeypatch, m, m.list, ord("N"), ctrl=True)
        assert edited == [m.rules[1], None]
        press(monkeypatch, m, m.list, wx.WXK_SPACE, ctrl=True)
        assert not m.rules[1].enabled and nvda.said[-1].startswith("Turned off: ") and "Disabled" in nvda.said[-1]
        assert rules[1].enabled                                           # the originals are Cancel's
        press(monkeypatch, m, m.list, wx.WXK_DELETE)
        assert [r.text for r in m.rules] == ["hello"] and nvda.said[-1].startswith("Removed: ")
        m.list.SetSelection(wx.NOT_FOUND)
        assert press(monkeypatch, m, m.list, wx.WXK_RETURN).GetSkipped()          # Enter is Save's when nothing is chosen
    finally:
        m.Destroy()


def test_the_hidden_messages_list_has_restore_in_its_menu_and_enter_stays_saves(
        top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import chat_filters as filters
    listen(monkeypatch)
    rule = filters.make_filter("exact", "hello")
    m = filter_manager(top, [rule])
    try:
        menus = menu_of(monkeypatch)
        ctx = wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition)
        m.hidden_gestures.on_menu(ctx)                                 # nothing hidden: nothing to restore
        assert menus == []
        m.hidden = [{"text": "hello", "when": 1}]                     # type: ignore[list-item]
        m.messages.Set(["hello - hidden by Exact message"])
        m.messages.SetSelection(0)
        m.hidden_gestures.on_menu(ctx)
        assert [(label, on) for label, _h, on in menus[0]] == [("&Restore selected message", True)]
        assert press(monkeypatch, m, m.messages, wx.WXK_RETURN).GetSkipped()
        menus[0][0][1](wx.CommandEvent())
        assert not m.rules[0].enabled
    finally:
        m.Destroy()


# ---------------------------------------------------------------------------------------- the bag
def bag_window(top: Any, monkeypatch: pytest.MonkeyPatch, **profile: Any) -> Any:
    from unclefarmer.gui import bagmanager
    p = settings.load_profile("Hero")
    p["scan"] = {"bag": [{"name": n, "count": 4} for n in ("Milkfish", "Carp")]}
    p.update(profile)
    settings.save_profile("Hero", p)
    d = bagmanager.BagManagerDialog(top, "Hero", settings.load_profile("Hero"))
    monkeypatch.setattr(d, "EndModal", returning(None))
    return d


def test_alt_right_and_left_move_a_bag_item_to_the_list_beside_it(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    d = bag_window(top, monkeypatch)
    try:
        lists = d.item_lists
        assert lists.members("keep") == ["Carp", "Milkfish"]
        lists.lists["keep"].SetSelection(1)
        press(monkeypatch, d, lists.lists["keep"], wx.WXK_RIGHT, alt=True)
        assert lists.members("store") == ["Milkfish"] and lists.members("keep") == ["Carp"]
        assert nvda.said == ["Milkfish moved to Store"]
        said = len(nvda.said)
        press(monkeypatch, d, lists.lists["keep"], wx.WXK_LEFT, alt=True)               # the first list: nothing on its left
        assert nvda.said[said:] == ["Move to the list on the left can't be used now."]
        lists.lists["throw"].SetSelection(wx.NOT_FOUND)
        press(monkeypatch, d, lists.lists["throw"], wx.WXK_RIGHT, alt=True)             # the last: nothing on its right
        assert nvda.said[-1] == "Move to the list on the right can't be used now."
        lists.lists["store"].SetSelection(0)
        press(monkeypatch, d, lists.lists["store"], wx.WXK_LEFT, alt=True)               # and back
        assert lists.members("keep") == ["Carp", "Milkfish"]
        assert d.rules["milkfish"]["action"] == "keep"
    finally:
        d.Destroy()


def test_a_bag_menu_moves_to_any_other_list_and_other_items_can_add(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import bagmanager
    nvda = listen(monkeypatch)
    d = bag_window(top, monkeypatch)
    try:
        lists = d.item_lists
        lists.lists["keep"].SetSelection(0)
        menus = menu_of(monkeypatch)
        lists.gestures["keep"].on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
        labels = [label for label, _h, _on in menus[0]]
        assert labels == ["&Add an item...\tCtrl+N", "Move to st&orehouse\tAlt+Right", "Move to se&ll",
                          "Move to thro&w away"]
        menus[0][3][1](wx.CommandEvent())                              # sell is two lists away: no key, only the menu
        assert lists.members("throw") == ["Carp"]

        class Entry:
            def __init__(self, *_a: Any) -> None: ...

            def ShowModal(self) -> int:
                return wx.ID_OK

            def GetValue(self) -> str:
                return "Salmon"

            def Destroy(self) -> None: ...
        monkeypatch.setattr(bagmanager.wx, "TextEntryDialog", Entry)
        press(monkeypatch, d, lists.lists["keep"], ord("N"), ctrl=True)
        assert "Salmon" in lists.members("keep") and nvda.said[-1] == "Salmon added to Keep"
        shard_menus = len(menus)
        d.shard_lists.gestures["throw"].on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
        assert len(menus) == shard_menus                                  # no shard: the list is empty, no dead menu
        assert nvda.said[-1] == "The list is empty."
    finally:
        d.Destroy()


def test_the_supplies_list_adds_and_removes_by_key_and_enter_stays_saves(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import bagrules
    from unclefarmer.gui import bagmanager
    nvda = listen(monkeypatch)
    d = bag_window(top, monkeypatch, restock=[bagrules.new_supply("Red Potion"), bagrules.new_supply("Blue Potion")])
    try:
        mine = [r for r in d.supplies if r["item"] in ("Red Potion", "Blue Potion")]
        d.supply_list.SetSelection(d.supplies.index(mine[0]))
        press(monkeypatch, d, d.supply_list, wx.WXK_DELETE)
        assert mine[0] not in d.supplies and mine[1] in d.supplies and nvda.said[-1].startswith("Removed: Red Potion")
        assert press(monkeypatch, d, d.supply_list, wx.WXK_RETURN).GetSkipped()
        assert press(monkeypatch, d, d.supply_list, wx.WXK_SPACE).GetSkipped()      # a tick is the list's own

        class Entry:
            def __init__(self, *_a: Any) -> None: ...

            def ShowModal(self) -> int:
                return wx.ID_OK

            def GetValue(self) -> str:
                return "Green Potion"

            def Destroy(self) -> None: ...
        monkeypatch.setattr(bagmanager.wx, "TextEntryDialog", Entry)
        press(monkeypatch, d, d.supply_list, ord("N"), ctrl=True)
        assert d.supplies[-1]["item"] == "Green Potion"
    finally:
        d.Destroy()


def test_gestures_after_copying_from_another_character_act_on_the_copied_rows(top: Any,
                                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    listen(monkeypatch)
    d = bag_window(top, monkeypatch)
    try:
        d.rules["carp"] = {"action": "sell", "keep": 2}                  # what a copy from another character leaves
        d.shard_lists.fill()
        d.item_lists.fill()
        lists = d.item_lists
        assert lists.members("sell") == ["Carp"]
        lists.lists["sell"].SetSelection(0)
        press(monkeypatch, d, lists.lists["sell"], wx.WXK_LEFT, alt=True)
        assert d.rules["carp"] == {"action": "store", "keep": 2}         # only the action; what else it held is kept
    finally:
        d.Destroy()


# ---------------------------------------------------------------------------------------- the Keyboard Manager
def test_the_keyboard_lists_edit_and_toggle_only_what_can_be_prepared(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import keyboard
    from unclefarmer.gui.keyboard import KeyboardDialog
    nvda = listen(monkeypatch)
    notes: list[str] = []
    asked(monkeypatch, wx.OK, notes)
    d = KeyboardDialog(top, "Hero", 42)
    try:
        d.draft.skills = {1: keyboard.Binding(id=12, name="Bull's Eye"), 2: keyboard.Binding(id=13, name="Wolf Bite")}
        d._fill()
        skills = d.controls["skills"]
        skills.SetSelection(0)
        press(monkeypatch, d, skills, wx.WXK_SPACE, ctrl=True)
        assert d.draft.prepare == [1] and nvda.said[-1].startswith("Turned on: ") and "prepare when applied" in nvda.said[-1]
        press(monkeypatch, d, skills, wx.WXK_SPACE, ctrl=True)
        assert d.draft.prepare == [] and nvda.said[-1].startswith("Turned off: ")
        skills.SetSelection(1)                                       # a skill that is no self-buff: it says so, no box
        press(monkeypatch, d, skills, wx.WXK_SPACE, ctrl=True)
        assert d.draft.prepare == [] and nvda.said[-1] == "Toggle preparation can't be used now." and notes == []
        skills.SetSelection(5)                                       # nothing bound there
        press(monkeypatch, d, skills, wx.WXK_SPACE, ctrl=True)
        assert nvda.said[-1] == "Toggle preparation can't be used now." and notes == []
        edited: list[str] = []
        def into_edited(kind: str) -> None:
            edited.append(kind)
        monkeypatch.setattr(d, "_edit", into_edited)
        press(monkeypatch, d, skills, wx.WXK_RETURN)
        press(monkeypatch, d, d.controls["phrases"], wx.WXK_RETURN)
        assert edited == ["skills", "phrases"]
        assert press(monkeypatch, d, d.controls["items"], wx.WXK_SPACE, ctrl=True).GetSkipped()    # no preparing there
    finally:
        d.Destroy()


# ---------------------------------------------------------------------------------------- the market
@pytest.fixture
def market_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    from test_market_window import _host
    from unclefarmer.engine import market
    from unclefarmer.gui import market as window
    monkeypatch.setattr(market, "folder", lambda: str(tmp_path))
    app = wx.GetApp() or wx.App(False)
    host = _host()
    market.write_file(market.SAVED_FILE, {"items": [{"name": "Stone", "max": 5}, {"name": "Herb"}], "sellers": []})
    w = window.MarketFrame(host, 0, "someone")                       # type: ignore[arg-type]
    yield w
    w.Destroy()
    host.Destroy()
    del app


def test_the_market_list_asks_before_the_key_removes_and_says_it_once(market_window: Any,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import market
    w = market_window
    nvda = listen(monkeypatch)
    questions = asked(monkeypatch, wx.NO)
    listgestures.select_row(w.items, 0)
    press(monkeypatch, w, w.items, wx.WXK_DELETE)
    assert questions == ["Delete Stone from my list?"] and [i["name"] for i in w.saved["items"]] == ["Stone", "Herb"]
    assert nvda.said == []
    asked(monkeypatch, wx.YES)
    press(monkeypatch, w, w.items, wx.WXK_DELETE)
    assert [i["name"] for i in w.saved["items"]] == ["Herb"] and nvda.said == ["removed from my list: Stone"]
    assert [i["name"] for i in market.read_file(market.SAVED_FILE)["items"]] == ["Herb"]
    questions = asked(monkeypatch, wx.NO)                                # the button has always taken it off at once
    listgestures.select_row(w.items, 0)
    w.forget()
    assert questions == [] and w.saved["items"] == []


def test_an_item_that_is_not_on_my_list_says_it_cannot_instead_of_an_error_box(market_window: Any,
                                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine.market import ListRow
    w = market_window
    nvda = listen(monkeypatch)
    notes: list[str] = []
    asked(monkeypatch, wx.YES, notes)
    w.rows = [ListRow(100, "Lesser Blood", lots=2, qty=3, cheapest=5, usual=6)]
    w.category.SetSelection(1)
    w.show_items()
    listgestures.select_row(w.items, 0)
    press(monkeypatch, w, w.items, wx.WXK_DELETE)
    assert nvda.said == ["Delete from my list can't be used now."] and len(w.saved["items"]) == 2
    menus = menu_of(monkeypatch)
    w.gestures.on_menu(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, 0, wx.DefaultPosition))
    on = {label.split("\t")[0]: on for label, _h, on in menus[0]}
    assert on["&Delete from my list"] is False and on["&Search"] is True and on["Search my &whole list"] is True


def test_enter_in_the_market_list_searches_and_the_menu_does_not_take_the_focus_back(
        market_window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    w = market_window
    listen(monkeypatch)
    searched: list[str] = []
    monkeypatch.setattr(w, "search_item", lambda: searched.append("item"))
    listgestures.select_row(w.items, 1)
    assert not press(monkeypatch, w, w.items, wx.WXK_RETURN).GetSkipped() and searched == ["item"]
    from gesture_tools import choose_in_menu, where_focus_goes
    monkeypatch.setattr(w, "remember", lambda: None)
    monkeypatch.setattr(w, "start_list_search", lambda: None)
    given = where_focus_goes(monkeypatch, list=w.items)
    choose_in_menu(w.items, monkeypatch, "Search")                     # takes the focus to the results: not taken back
    assert searched == ["item", "item"] and given == []
    choose_in_menu(w.items, monkeypatch, "Search my whole list")
    assert given == []
    choose_in_menu(w.items, monkeypatch, "Remember this item")         # an entry that leaves the focus where it is
    assert given == ["list"]


def test_a_list_the_player_cannot_see_gets_no_keys(market_window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    w = market_window
    nvda = listen(monkeypatch)
    w.kind.SetSelection(2)                                           # By seller ID: the items list is hidden
    w.sync_kind()
    assert not w.items.IsShown()
    listgestures.select_row(w.items, 0)
    event = press(monkeypatch, w, w.items, wx.WXK_DELETE)
    assert not event.GetSkipped() and nvda.said == ["Delete from my list can't be used now."] and len(w.saved["items"]) == 2


# ---------------------------------------------------------------------------------------- the shortcuts and the keys
def test_enter_in_the_shortcuts_list_takes_the_keys_for_the_selected_action(top: Any,
                                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import shortcuts
    from unclefarmer.gui.shortcutkeys import ShortcutsDialog
    nvda = listen(monkeypatch)
    d = ShortcutsDialog(top, shortcuts.defaults())
    try:
        caught: list[int] = []
        monkeypatch.setattr(d, "catch_keys", lambda: caught.append(listgestures.first_selected(d.rows)))
        listgestures.select_row(d.rows, 3)
        assert not press(monkeypatch, d, d.rows, wx.WXK_RETURN).GetSkipped() and caught == [3]
        assert press(monkeypatch, d, d.rows, wx.WXK_DELETE).GetSkipped() and nvda.said == []          # nothing to remove here
        assert press(monkeypatch, d, d.rows, ord("N"), ctrl=True).GetSkipped() and nvda.said == []
    finally:
        d.Destroy()


def test_the_shortcuts_menu_leaves_the_focus_on_the_keys_box_when_it_takes_the_keys(
        top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Press the keys and Default for this one end on the Keys box (so the new keys are read out): the menu may
    not put the focus back on the list after them. A greyed or a window-wide entry still gives it back."""
    from gesture_tools import choose_in_menu, where_focus_goes
    from unclefarmer import shortcuts
    from unclefarmer.gui.shortcutkeys import ShortcutsDialog
    listen(monkeypatch)
    d = ShortcutsDialog(top, shortcuts.defaults())
    try:
        monkeypatch.setattr(d, "catch_keys", lambda: d.keys.SetFocus())
        listgestures.select_row(d.rows, 3)
        given = where_focus_goes(monkeypatch, list=d.rows, keys=d.keys)
        choose_in_menu(d.rows, monkeypatch, "Press the keys...")
        assert given == ["keys"]
        given.clear()
        choose_in_menu(d.rows, monkeypatch, "Default for this one")
        assert given == ["keys"]
        given.clear()
        choose_in_menu(d.rows, monkeypatch, "All the defaults")
        assert given == ["list"]
    finally:
        d.Destroy()


def silencer_dialog(top: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from unclefarmer.gui.silencer import SilencerDialog
    old = [{"id": 5, "name": "Bell", "muted": False}, {"id": 6, "name": "", "muted": False},
           {"id": 7, "name": "Rain", "muted": True}]
    monkeypatch.setattr("unclefarmer.gui.silencer.silencer.load", lambda strict=False: copy.deepcopy(old))
    d = SilencerDialog(top, 42, "Hero", lambda: None, start_discovery=False)
    d.discovered({5, 6, 7, 10})                                  # the sounds are read: Add can be used
    return d


def test_the_silencers_menu_add_takes_the_focus_to_the_sound_id_box_and_the_rest_keeps_it_on_the_list(
        top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The menu's Add only moves the focus: the menu may not hand it straight back to the list, or Add would do
    nothing at all (Ctrl+N, which isn't a menu, did). The other entries leave it on the list they were chosen on."""
    from gesture_tools import choose_in_menu, where_focus_goes
    listen(monkeypatch)
    d = silencer_dialog(top, monkeypatch)
    try:
        control = d.lists[False]
        control.SetSelection(0)
        given = where_focus_goes(monkeypatch, list=control, entry=d.entry)
        choose_in_menu(control, monkeypatch, "Add")
        assert given == ["entry"]
        given.clear()
        press(monkeypatch, d, control, ord("N"), ctrl=True)       # the key goes to the same place
        assert given == ["entry"]
        given.clear()
        choose_in_menu(control, monkeypatch, "Move to Mute List")
        assert given == ["list"] and [r["muted"] for r in d.rows] == [True, False, True]
        given.clear()
        choose_in_menu(control, monkeypatch, "Remove")
        assert given == ["list"] and [r["id"] for r in d.rows] == [5, 7]
    finally:
        d.Destroy()


def test_the_silencers_menu_add_is_said_to_be_unavailable_until_the_sounds_are_read(
        top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from gesture_tools import choose_in_menu, where_focus_goes
    nvda = listen(monkeypatch)
    d = silencer_dialog(top, monkeypatch)
    try:
        d.add_button.Disable()                                    # (still reading the sounds)
        control = d.lists[False]
        control.SetSelection(0)
        given = where_focus_goes(monkeypatch, list=control, entry=d.entry)
        choose_in_menu(control, monkeypatch, "Add")               # (greyed in the real menu; it says so if it is reached)
        assert nvda.said == ["Add can't be used now."] and given == ["list"]
        press(monkeypatch, d, control, ord("N"), ctrl=True)
        assert nvda.said[-1] == "Add can't be used now." and given == ["list"]       # never on the box
    finally:
        d.Destroy()


def test_the_silencer_says_where_a_sound_went_in_any_language(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The list's name is read out without the letter some translations put in brackets ("(&M):")."""
    from unclefarmer import i18n
    nvda = listen(monkeypatch)
    d = silencer_dialog(top, monkeypatch)
    try:
        control = d.lists[False]
        control.SetSelection(0)
        words = {"&Muted Sounds:": "Sonidos silenciados (&M):", "S&ounds:": "Sons &muets :"}

        def translated(text: str, **values: Any) -> str:
            return words.get(text, text).format(**values)
        monkeypatch.setattr("unclefarmer.gui.silencer._", translated)
        press(monkeypatch, d, control, wx.WXK_RETURN)
        assert nvda.said == ["Bell (5) moved to Sonidos silenciados"]
        d.lists[True].SetSelection(0)
        press(monkeypatch, d, d.lists[True], wx.WXK_RETURN)
        assert nvda.said[-1] == "Bell (5) moved to Sons muets"
        assert i18n.label_name("S&ounds:") == "Sounds"
    finally:
        d.Destroy()


def test_pets_move_with_alt_and_keep_their_ticks_and_the_keys_list_changes_a_key_on_enter(
        top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import profile
    nvda = listen(monkeypatch)
    d = profile.ProfileDialog(top, "Hero")
    try:
        d.pets = [{"name": "Rex", "use": True, "extra": 1}, {"name": "Fido", "use": False}]
        d.show_pets(0)
        press(monkeypatch, d, d.pet_list, wx.WXK_DOWN, alt=True)
        assert [p["name"] for p in d.pets] == ["Fido", "Rex"] and d.pets[1] == {"name": "Rex", "use": True, "extra": 1}
        assert d.pet_list.IsChecked(1) and not d.pet_list.IsChecked(0)
        assert nvda.said[-1] == "Moved to place 2 of 2: Rex."
        assert press(monkeypatch, d, d.pet_list, wx.WXK_RETURN).GetSkipped()           # no main action: Save's
    finally:
        d.Destroy()


def test_enter_in_the_keys_list_changes_the_key_once(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import profile
    listen(monkeypatch)
    d = profile.AdvancedDialog(top, "Hero", settings.load_profile("Hero"))
    try:
        changed: list[int] = []
        monkeypatch.setattr(d, "change_key", lambda: changed.append(listgestures.first_selected(d.key_list)))
        listgestures.select_row(d.key_list, 2)
        assert not press(monkeypatch, d, d.key_list, wx.WXK_RETURN).GetSkipped()
        assert changed == [2]
    finally:
        d.Destroy()


# ---------------------------------------------------------------------------------------- old data survives a save
def test_a_saved_gathering_profile_survives_a_gesture_and_a_save_unchanged(top: Any,
                                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """Open an old profile, take one place off with the key, save: the other place is written as it was, key
    for key, and everything else of the profile is as it was."""
    listen(monkeypatch)
    keep = {"skill": "Fishing", "map": 5281, "x": 3, "y": 4, "name": "Pond"}
    drop = {"skill": "Fishing", "map": 5282, "x": 5, "y": 6}
    p = settings.load_profile("Hero")
    p["gathering"] = {"gang": False, "gangs": ["", "Alpha"], "places": [keep, drop]}
    p["unrelated"] = {"kept": [1, 2, 3]}
    settings.save_profile("Hero", p)
    before = settings.load_profile("Hero")
    d = gathering_window(top)
    try:
        d.list.SetSelection(1)
        press(monkeypatch, d, d.list, wx.WXK_DELETE)
        press(monkeypatch, d, d.gang_list, wx.WXK_DOWN, alt=True)
        press(monkeypatch, d, d.gang_list, wx.WXK_UP, alt=True)                      # moved and moved back
        monkeypatch.setattr(d, "EndModal", returning(None))
        d.done(wx.ID_OK)
    finally:
        d.Destroy()
    after = settings.load_profile("Hero")
    assert after["gathering"]["places"] == [keep] and after["gathering"]["gangs"] == ["", "Alpha"]
    assert after["unrelated"] == before["unrelated"]
    assert {k: v for k, v in after.items() if k not in ("gathering", "gem_keep_arnebia")} == \
        {k: v for k, v in before.items() if k not in ("gathering", "gem_keep_arnebia")}


def test_a_silencer_draft_keeps_every_other_row_as_it_was(top: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.silencer import SilencerDialog
    listen(monkeypatch)
    old = [{"id": 5, "name": "Bell", "muted": False}, {"id": 6, "name": "", "muted": False},
           {"id": 7, "name": "Rain", "muted": True}]
    monkeypatch.setattr("unclefarmer.gui.silencer.silencer.load", lambda strict=False: copy.deepcopy(old))
    d = SilencerDialog(top, 42, "Hero", lambda: None, start_discovery=False)
    try:
        d.lists[False].SetSelection(0)
        press(monkeypatch, d, d.lists[False], wx.WXK_RETURN)                       # Bell: to the other list
        assert d.rows == [dict(old[0], muted=True), old[1], old[2]]
        press(monkeypatch, d, d.lists[True], wx.WXK_DELETE)
        assert d.rows == [old[1], old[2]]                                          # the rows nobody touched, as they were
    finally:
        d.Destroy()
