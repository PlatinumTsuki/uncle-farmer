# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""Deleting a plan, a script or a keyboard profile that something still names disables what named it - never
deletes it - says so, enables it again when the thing is made again, and lists it (engine/lost.py).

The what-ifs: nothing names it, a half-written file, what the player had turned off, the same thing twice,
another case, a plan and a script of one name, a script with a dot in its name, one file that can't be written,
a damaged mark, the live Scheduler, a "once" schedule whose day has passed, two characters with one display
name, an Autopilot day written out as a script, the second way a keyboard profile is lost (moved to another
scope), and what is on and names something that isn't there."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import jsonio, lostmark, paths, schedule, settings
from unclefarmer.engine import autopilot, chain, keyboard, lost, plan as plans, triggers, uses

HERO = "Hero\x1fS1\x1f1"
BOB = "Bob\x1fS1\x1f2"
NOW = dt.datetime(2026, 12, 22, 12, 0)
LATER = NOW + dt.timedelta(hours=2)


def short(key: str) -> str:
    return key.split("\x1f")[0]


def got(sched: schedule.Scheduler | None, sid: str) -> dict[str, Any]:
    """The schedule with that id, which must be there."""
    s = sched.get(sid) if sched is not None else None
    assert s is not None
    return s


@pytest.fixture(autouse=True)
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(schedule, "SCHEDULES", str(tmp_path / "schedules.json"))
    monkeypatch.setattr(chain, "CHAIN_FILE", str(tmp_path / "chain.json"))
    monkeypatch.setattr(settings, "profile_display", short)


@pytest.fixture
def sched() -> schedule.Scheduler:
    return schedule.Scheduler(schedule.SCHEDULES)


def add(sched: schedule.Scheduler, item: str, character: str = HERO, repeat: str = schedule.DAILY,
        **more: Any) -> dict[str, Any]:
    return sched.add({"item": item, "character": character, "repeat": repeat, "time": "06:30", "date": "",
                      "days": [], "enabled": True, **more}, NOW)


def make_plan(name: str) -> None:
    plans.save(dict(plans.PLAN_DEFAULTS, name=name, spots=[]))


def write_script(name: str, text: str = "# x\n") -> None:
    with open(plans.script_path(name), "w", encoding="utf-8") as f:
        f.write(text)


def step_row(action: str, enabled: bool = True, deterministic: bool = False, **more: Any) -> dict[str, Any]:
    return {"action": action, "delay": 1.5, "enabled": enabled, "deterministic": deterministic, **more}


def lists(**stages: list[dict[str, Any]]) -> dict[str, Any]:
    return {"trigger_sequences": {stage: {"steps": rows} for stage, rows in stages.items()}}


def rows_of(key: str, stage: str = "before") -> list[dict[str, Any]]:
    return settings.load_profile(key)["trigger_sequences"][stage]["steps"]


def delete(kind: str, name: str, sched: schedule.Scheduler | None, **where: str) -> lost.Result:
    """The way the window does it: ask what names it, delete it, disable what named it."""
    refs = uses.found(kind, name, scheduler=sched, **where)
    if kind == "plan":
        plans.delete(name)
    elif kind == "script":
        os.remove(plans.script_path(name))
    return lost.disable(kind, name, refs, sched, NOW)


def on_file() -> list[dict[str, Any]]:
    return schedule.read(schedule.SCHEDULES)


# ---------------------------------------------------------------- disabling
def test_nothing_named_changes_nothing(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    res = delete("plan", "Night", sched)
    assert res.total() == 0 and res.spoken("plan", "Night") == "" and res.lines == []
    assert not os.path.exists(schedule.SCHEDULES) and not os.path.exists(chain.CHAIN_FILE)


def test_a_plan_disables_every_kind_of_referrer(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    first, second = add(sched, "plan:Night"), add(sched, "plan:Night", BOB)
    other = add(sched, "plan:Other")
    day = add(sched, "plan:Night", HERO)                         # the schedule the Autopilot window keeps for Hero
    chain.save([chain.Row(HERO, "plan", "night"), chain.Row(BOB, "autopilot"), chain.Row("Cy", "plan", "Other")], "close")
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night", "autopilot_schedule": day["id"]})
    settings.save_profile(BOB, {"autopilot_plan": "plan:Night"})
    res = delete("plan", "Night", sched)
    assert (res.schedules, res.chain, res.days, res.steps) == (2, 1, 2, 0)      # the day's schedule goes with its day
    for sid in (first["id"], second["id"], day["id"]):
        s = got(sched, sid)
        assert s is not None and not s["enabled"] and s[schedule.LOST] == "plan:Night"
        assert s["handled"] == first["handled"] and s["time"] == "06:30"         # everything else stays
    assert got(sched, other["id"])["enabled"] and schedule.LOST not in got(sched, other["id"])
    assert got(sched, first["id"])["history"][-1]["outcome"] == "disabled"
    assert [r.lost for r in chain.load()[0]] == ["plan:night", "", ""]            # as the row wrote it
    assert chain.load()[1] == "close"
    assert settings.load_profile(HERO)[lostmark.DAY_KEY] == "plan:Night"
    assert settings.load_profile(BOB)[lostmark.DAY_KEY] == "plan:Night"
    text = res.spoken("plan", "Night")
    assert text.startswith("Deleted plan Night. Disabled, not deleted: 2 schedules, 1 character chain row, "
                           "2 Autopilot days.") and text.endswith("Run, Disabled items lists them.")
    assert len(res.lines) == 5 and all("plan Night was deleted" in line for line in res.lines)


def test_one_thing_is_said_with_its_own_number(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    add(sched, "plan:Night")
    assert "1 schedule." in delete("plan", "Night", sched).spoken("plan", "Night")


def test_a_script_disables_schedules_and_every_step_naming_it(sched: schedule.Scheduler) -> None:
    write_script("Chores")
    add(sched, "script:Chores")
    settings.save_profile(HERO, lists(before=[step_row("sell_shards"), step_row("script:Chores", deterministic=True),
                                              step_row("script:chores"), step_row("script:Other")],
                                      after=[step_row("script:Chores")]))
    settings.save_profile(BOB, lists(after=[step_row("script:Chores")]))
    settings.save_profile("Cy", lists(before=[step_row("script:Elsewhere")]))
    res = delete("script", "Chores", sched)
    assert (res.schedules, res.steps, res.strict) == (1, 4, 1)
    before = rows_of(HERO)
    assert [(r["action"], r["enabled"], r.get(lostmark.KEY)) for r in before] == [
        ("sell_shards", True, None), ("script:Chores", False, "script:Chores"),
        ("script:chores", False, "script:chores"), ("script:Other", True, None)]
    assert before[1]["delay"] == 1.5 and before[1]["deterministic"] is True        # only the switch and the mark change
    assert rows_of(HERO, "after")[0]["enabled"] is False and rows_of(BOB, "after")[0]["enabled"] is False
    assert rows_of("Cy")[0]["enabled"] is True
    text = res.spoken("script", "Chores")
    assert "4 Before or After list steps" in text and "One of those steps was set to stop the run if it failed" in text


def test_the_steps_that_would_stop_the_run_say_so_before_and_after(sched: schedule.Scheduler) -> None:
    write_script("Chores")
    settings.save_profile(HERO, lists(before=[step_row("script:Chores", deterministic=True)]))
    settings.save_profile(BOB, lists(before=[step_row("script:Chores", deterministic=True)]))
    refs = uses.found("script", "Chores", scheduler=sched)
    asked = uses.question("Delete Chores?", refs)
    assert asked.count("stops the run when it fails") == 2
    os.remove(plans.script_path("Chores"))
    assert "2 of those steps were set to stop the run if they failed" in lost.disable(
        "script", "Chores", refs, sched, NOW).spoken("script", "Chores")
    # and the entry in the list says it, so the player can weigh it when repairing
    assert all(e.strict and "stop the run if it failed" in e.line for e in lost.entries(sched, NOW))


def test_a_keyboard_profile_disables_only_the_steps_that_lose_it(sched: schedule.Scheduler) -> None:
    mine = keyboard.Profile(phrases={1: "x"}).model_dump(mode="json")
    keyboard.store(HERO, "character", "Mounts", mine)
    keyboard.store(HERO, "class", "Mounts", mine, "Hunter")           # (the class one is hidden by the character's)
    keyboard.store(BOB, "character", "Mounts", mine)
    name = keyboard.ACTION_PREFIX + "Mounts"
    for key, cls in ((HERO, "Hunter"), (BOB, "Mage"), ("Cy", "Hunter")):
        p = dict(settings.load_profile(key), scan={"class": cls}, **lists(before=[step_row(name)]))
        settings.save_profile(key, p)
    res = delete("keyboard", "Mounts", None, character=HERO, scope="character", cls="Hunter")
    keyboard.store(HERO, "character", "Mounts", None)
    # Hero's own is deleted but the class still holds it for Hero; Bob and Cy are not touched at all
    assert res.total() == 0 and rows_of(BOB)[0]["enabled"] is True and rows_of("Cy")[0]["enabled"] is True
    keyboard.store(HERO, "class", "Mounts", None, "Hunter")
    res = delete("keyboard", "Mounts", None, character=BOB, scope="character", cls="Mage")
    keyboard.store(BOB, "character", "Mounts", None)
    assert res.steps == 1 and rows_of(BOB)[0][lostmark.KEY] == name         # Bob owned it: it is gone for him
    assert rows_of(HERO)[0]["enabled"] is True                              # Hero's own list is for Hero's deletions


def test_a_class_profile_disables_the_steps_of_that_class_only() -> None:
    mine = keyboard.Profile(phrases={1: "x"}).model_dump(mode="json")
    keyboard.store(HERO, "class", "Mounts", mine, "Hunter")
    name = keyboard.ACTION_PREFIX + "Mounts"
    for key, cls in ((HERO, "Hunter"), ("Cy", "Hunter"), (BOB, "Mage")):
        settings.save_profile(key, dict(lists(before=[step_row(name)]), scan={"class": cls}))
    res = delete("keyboard", "Mounts", None, character=HERO, scope="class", cls="Hunter")
    assert res.steps == 2 and rows_of(BOB)[0]["enabled"] is True
    assert rows_of(HERO)[0][lostmark.KEY] == name and rows_of("Cy")[0][lostmark.KEY] == name


def test_moving_a_profile_to_another_scope_disables_the_steps_of_those_that_lose_it() -> None:
    """The second way a profile is lost: saved to another scope, so the characters that scope doesn't cover lose it."""
    mine = keyboard.Profile(phrases={1: "x"}).model_dump(mode="json")
    keyboard.store(HERO, "class", "Mounts", mine, "Hunter")
    name = keyboard.ACTION_PREFIX + "Mounts"
    for key in (HERO, "Cy"):
        settings.save_profile(key, dict(lists(before=[step_row(name)]), scan={"class": "Hunter"}))
    kept = uses.found("keyboard", "Mounts", character=HERO, scope="class", cls="Hunter", moved_to="class")
    assert list(kept) == []                                               # moved within the class: nobody loses it
    everyone = uses.found("keyboard", "Mounts", character=HERO, scope="class", cls="Hunter", moved_to="all")
    assert list(everyone) == []
    mine_only = uses.found("keyboard", "Mounts", character=HERO, scope="class", cls="Hunter", moved_to="character")
    assert [r.owner for r in mine_only] == ["Cy"]                         # Hero keeps it (its own now); Cy loses it
    res = lost.disable("keyboard", "Mounts", mine_only, None, NOW)
    assert res.steps == 1 and rows_of("Cy")[0][lostmark.KEY] == name and rows_of(HERO)[0]["enabled"] is True


def test_scripts_naming_a_keyboard_profile_are_said_and_never_edited() -> None:
    text = "# x\nkeyboard_profile 'Mounts'\nfarm\n"
    write_script("Morning", text)
    before = Path(plans.script_path("Morning")).read_bytes()
    refs = uses.found("keyboard", "Mounts")
    res = lost.disable("keyboard", "Mounts", refs, None, NOW)
    assert res.total() == 0 and res.scripts == ["Morning"]
    assert Path(plans.script_path("Morning")).read_bytes() == before
    said = res.spoken("keyboard", "Mounts")
    assert "Scripts that still name it stop at the line that names it: Morning." in said
    assert "Run, Disabled items lists them" not in said                    # nothing was disabled to list
    assert "can't be disabled" in uses.question("Delete it?", refs)


def test_what_the_player_turned_off_stays_off_after_the_thing_comes_back(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    mine = add(sched, "plan:Night", HERO, enabled=False)
    live = add(sched, "plan:Night", BOB)
    write_script("Chores")
    settings.save_profile(HERO, lists(before=[step_row("script:Chores", enabled=False)]))
    chain_off = None
    refs = uses.found("plan", "Night", scheduler=sched)
    assert [r.off for r in refs] == [True, False]
    plans.delete("Night")
    res = lost.disable("plan", "Night", refs, sched, NOW)
    assert res.schedules == 1 and schedule.LOST not in got(sched, mine["id"])
    assert got(sched, live["id"])[schedule.LOST] == "plan:Night"
    os.remove(plans.script_path("Chores"))
    lost.disable("script", "Chores", uses.found("script", "Chores", scheduler=sched), sched, NOW)
    assert lostmark.KEY not in rows_of(HERO)[0] and rows_of(HERO)[0]["enabled"] is False
    make_plan("Night")
    write_script("Chores")
    back, _listing = lost.restore(sched, LATER)
    assert back.schedules == 1 and got(sched, live["id"])["enabled"] is True
    assert got(sched, mine["id"])["enabled"] is False and rows_of(HERO)[0]["enabled"] is False
    assert chain_off is None


def test_turning_off_twice_changes_nothing_the_second_time(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Night")["id"]
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night"})
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")
    first = lost.disable("plan", "Night", refs, sched, NOW)
    kept = [open(p, "rb").read() for p in (schedule.SCHEDULES, chain.CHAIN_FILE)]
    second = lost.disable("plan", "Night", refs, sched, LATER)
    assert first.total() == 3 and second.total() == 0
    assert [open(p, "rb").read() for p in (schedule.SCHEDULES, chain.CHAIN_FILE)] == kept
    assert len(got(sched, sid)["history"]) == 1
    # asked again, they are already off, and say so
    again = uses.found("plan", "Night", scheduler=sched)
    assert [r.off for r in again] == [True, True, True]
    assert "These will be disabled" not in uses.question("Delete it?", again)
    assert "already disabled" in uses.question("Delete it?", again)


def test_case_is_ignored_to_find_and_exact_to_enable_again(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    sid = add(sched, "plan:night")["id"]                                 # (written in another case)
    assert [r.owner for r in uses.found("plan", "Night", scheduler=sched)] == [sid]
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")
    lost.disable("plan", "Night", refs, sched, NOW)
    assert got(sched, sid)[schedule.LOST] == "plan:night"
    make_plan("Night")                                                    # it names "night", which isn't there
    back, listing = lost.restore(sched, LATER)
    assert back.total() == 0 and got(sched, sid)["enabled"] is False
    assert "A plan called Night exists." in listing[0].line and not listing[0].back
    plans.delete("Night")
    make_plan("night")
    back, _listing = lost.restore(sched, LATER)
    assert back.schedules == 1 and got(sched, sid)["enabled"] is True


def test_a_keyboard_profile_is_found_by_its_exact_name() -> None:
    settings.save_profile(HERO, lists(before=[step_row(keyboard.ACTION_PREFIX + "Mounts")]))
    assert uses.found("keyboard", "mounts", character=HERO, scope="character") == []


def test_a_plan_and_a_script_of_one_name_are_two_things(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    write_script("Night")
    add(sched, "plan:Night")
    add(sched, "script:Night", BOB)
    delete("plan", "Night", sched)
    assert [bool(s["enabled"]) for s in sched.items] == [False, True]
    write_script("Night")                         # (the script is still there)
    back, _listing = lost.restore(sched, LATER)
    assert back.total() == 0                      # the plan is gone, so what named it stays off
    make_plan("Night")
    assert lost.restore(sched, LATER)[0].schedules == 1


def test_a_script_name_with_signs_is_found_and_enabled_the_way_schedules_read_it(sched: schedule.Scheduler) -> None:
    by_hand = os.path.join(paths.SCRIPTS, "ma.v2.mwf")                    # a file placed by hand keeps its name
    Path(by_hand).write_text("# x\n", encoding="utf-8")
    sid = add(sched, "script:ma.v2")["id"]
    refs = uses.found("script", "ma.v2", scheduler=sched)
    assert [r.owner for r in refs] == [sid]
    os.remove(by_hand)
    assert schedule.item_of(got(sched, sid)) == ("script", "ma_v2")        # what it resolves to once the file is gone
    lost.disable("script", "ma.v2", refs, sched, NOW)
    assert got(sched, sid)[schedule.LOST] == "script:ma.v2" and not got(sched, sid)["enabled"]
    Path(os.path.join(paths.SCRIPTS, "ma_v2.mwf")).write_text("# x\n", encoding="utf-8")   # saved by the program
    assert lost.restore(sched, LATER)[0].schedules == 1
    assert got(sched, sid)["enabled"] is True and schedule.LOST not in got(sched, sid)


def test_one_that_cannot_be_written_leaves_the_others_disabled(sched: schedule.Scheduler,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Night")["id"]
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night"})
    settings.save_profile(BOB, {"autopilot_plan": "plan:Night"})
    real = settings.save_profile

    def broken(character: str, data: dict[str, Any]) -> None:
        if character == BOB:
            raise OSError("the disk is full")
        real(character, data)
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")
    monkeypatch.setattr(settings, "save_profile", broken)
    res = lost.disable("plan", "Night", refs, sched, NOW)
    monkeypatch.setattr(settings, "save_profile", real)
    assert res.schedules == 1 and res.chain == 1 and res.days == 1                # Hero's was done, Bob's wasn't
    assert settings.load_profile(HERO)[lostmark.DAY_KEY] == "plan:Night"
    assert lostmark.DAY_KEY not in settings.load_profile(BOB)
    assert got(sched, sid)[schedule.LOST] == "plan:Night"
    said = res.spoken("plan", "Night")
    assert "Couldn't disable the Autopilot days: the disk is full" in said


def test_schedules_that_cannot_be_written_are_put_back_and_said(sched: schedule.Scheduler,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Night")["id"]
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")

    def refuse(*_a: object, **_k: object) -> None:
        raise OSError("locked")
    monkeypatch.setattr(schedule, "save", refuse)
    res = lost.disable("plan", "Night", refs, sched, NOW)
    assert res.schedules == 0 and res.chain == 1                        # the chain was still done
    assert got(sched, sid)["enabled"] is True and schedule.LOST not in got(sched, sid)    # put back as it was
    assert "Couldn't disable the schedules: locked" in res.spoken("plan", "Night")


def test_with_no_schedule_list_open_the_chain_and_lists_are_still_done() -> None:
    make_plan("Night")
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    schedule.save([{"id": "a1", "item": "plan:Night", "character": HERO, "repeat": "daily", "time": "06:30",
                    "date": "", "days": [], "enabled": True, "handled": "2026-12-01 10:00", "history": []}], schedule.SCHEDULES)
    refs = uses.found("plan", "Night")
    plans.delete("Night")
    res = lost.disable("plan", "Night", refs, None, NOW)
    assert res.chain == 1 and res.schedules == 0 and res.failed        # said, never a second writer of the file
    assert schedule.read(schedule.SCHEDULES)[0]["enabled"] is True


def test_a_damaged_mark_or_list_is_passed_by(sched: schedule.Scheduler) -> None:
    schedule.save([{"id": "a1", "item": "plan:Night", "character": HERO, "repeat": "daily", "time": "06:30", "date": "",
                    "days": [], "enabled": False, "handled": None, "history": [], schedule.LOST: 5},
                   {"id": "a2", "item": "plan:Night", "character": HERO, "repeat": "daily", "time": "06:30", "date": "",
                    "days": [], "enabled": True, "handled": None, "history": [], schedule.LOST: "plan:Night"}],
                  schedule.SCHEDULES)
    again = schedule.Scheduler(schedule.SCHEDULES)
    assert schedule.LOST not in again.items[0] and schedule.LOST not in again.items[1]     # (5, and one that is on)
    jsonio.save(chain.CHAIN_FILE, {"rows": [{"profile": HERO, "do": "plan", "plan": "Night", lostmark.KEY: ""},
                                            {"profile": BOB, "do": "plan", "plan": "Night", lostmark.KEY: 7},
                                            {"profile": "Cy", "do": "plan", "plan": "Night", lostmark.KEY: "nope"},
                                            {"profile": "Di", "do": "autopilot", lostmark.KEY: "plan:Night"}]})
    assert [r.lost for r in chain.load()[0]] == ["", "", "", ""]
    for bad in (5, "", "nonsense", "plan:", "tool:restock", None):
        assert triggers.step("script:Chores", enabled=False, lost=bad) == {
            "action": "script:Chores", "delay": 0.0, "enabled": False, "deterministic": False}
    assert triggers.step("script:Chores", enabled=True, lost="script:Chores") == {       # (a step that is on has none)
        "action": "script:Chores", "delay": 0.0, "enabled": True, "deterministic": False}
    settings.save_profile(HERO, {"trigger_sequences": 5, lostmark.DAY_KEY: 5})
    settings.save_profile(BOB, {"trigger_sequences": {"before": {"steps": "no"}}})
    assert lost.disable("script", "Chores", uses.found("script", "Chores"), None, NOW).total() == 0
    listing = lost.entries(sched, NOW)
    assert [e for e in listing if e.group == 1] == [] and HERO in listing.stale     # (the damaged day mark is for cleaning)


def test_a_profile_with_the_old_ticks_has_nothing_to_disable() -> None:
    settings.save_profile(HERO, {"sell_shards_before_farming": True, "restock_after_farming": True})
    assert uses.found("script", "Chores") == []
    assert lost.disable("script", "Chores", [], None, NOW).total() == 0


def test_two_characters_with_one_display_name_each_get_their_own_mark() -> None:
    twin = "Hero\x1fS2\x1f9"
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night"})
    settings.save_profile(twin, {"autopilot_plan": "plan:Other"})
    res = lost.disable("plan", "Night", uses.found("plan", "Night"), None, NOW)
    assert res.days == 1
    assert settings.load_profile(HERO)[lostmark.DAY_KEY] == "plan:Night"
    assert lostmark.DAY_KEY not in settings.load_profile(twin)


# ---------------------------------------------------------------- the Autopilot day
def test_a_day_written_out_as_a_script_keeps_running_and_is_not_disabled(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night", "autopilot_how": "script"})
    write_script(autopilot.script_name(autopilot.DAY_SCRIPT, "Hero"), "# the day\nfarm map=1503\n")
    refs = uses.found("plan", "Night", scheduler=sched)
    assert [(r.where, r.works) for r in refs] == [(uses.AUTOPILOT, True)]
    asked = uses.question("Delete it?", refs)
    assert "its script of the day keeps its own copy of the plan and still runs" in asked
    assert "These will be disabled" not in asked and "These stay as they are" in asked
    plans.delete("Night")
    res = lost.disable("plan", "Night", refs, sched, NOW)
    assert res.total() == 0 and res.spoken("plan", "Night") == ""
    assert lostmark.DAY_KEY not in settings.load_profile(HERO)
    assert list(lost.entries(sched, NOW)) == []                          # it works: not listed as broken either


def test_a_day_with_no_script_written_is_disabled_like_the_lists_one(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night", "autopilot_how": "script"})   # (no script yet)
    res = delete("plan", "Night", sched)
    assert res.days == 1 and settings.load_profile(HERO)[lostmark.DAY_KEY] == "plan:Night"


def test_the_day_that_farms_the_best_map_names_no_plan(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night", "autopilot_farm": "best"})
    assert uses.found("plan", "Night", scheduler=sched) == []


def test_a_day_and_the_daily_schedule_it_keeps_are_one_thing(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    own = add(sched, "plan:Night")["id"]
    own2 = add(sched, "plan:Night", HERO, repeat=schedule.DAILY)["id"]            # one the player made themselves
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night", "autopilot_schedule": own})
    refs = uses.found("plan", "Night", scheduler=sched)
    assert sorted(r.where for r in refs) == [uses.AUTOPILOT, uses.SCHEDULE]
    assert [r.owner for r in refs if r.where == uses.SCHEDULE] == [own2]
    assert len(uses.of("plan", "Night")) == 2
    plans.delete("Night")
    res = lost.disable("plan", "Night", refs, sched, NOW)
    assert (res.schedules, res.days) == (1, 1) and not got(sched, own)["enabled"] and not got(sched, own2)["enabled"]
    entries = lost.entries(sched, NOW)
    assert [e.where for e in entries] == [uses.SCHEDULE, uses.AUTOPILOT]         # the day's own schedule is not listed twice


# ---------------------------------------------------------------- enabling again
def test_making_the_thing_again_enables_only_what_it_disabled(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Night")["id"]
    day = add(sched, "plan:Night")["id"]
    chain.save([chain.Row(HERO, "plan", "Night"), chain.Row(BOB, "gather")], "stay")
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night", "autopilot_schedule": day})
    write_script("Chores")
    settings.save_profile(BOB, lists(after=[step_row("script:Chores"), step_row("script:Chores", enabled=False)]))
    delete("plan", "Night", sched)
    delete("script", "Chores", sched)
    assert not got(sched, sid)["enabled"]
    kept = got(sched, sid)["handled"]
    assert lost.restore(sched, LATER)[0].total() == 0                      # nothing is there yet
    make_plan("Night")
    write_script("Chores")
    back, _listing = lost.restore(sched, LATER)
    assert (back.schedules, back.chain, back.days, back.steps) == (1, 1, 1, 1)
    s = got(sched, sid)
    assert s["enabled"] is True and schedule.LOST not in s and s["handled"] == schedule.stamp(LATER) != kept
    assert got(sched, day)["enabled"] is True                                # the day's schedule came back with its day
    assert chain.load()[0][0].lost == "" and lostmark.DAY_KEY not in settings.load_profile(HERO)
    assert [r["enabled"] for r in rows_of(BOB, "after")] == [True, False]
    assert all(lostmark.KEY not in r for r in rows_of(BOB, "after"))
    said = back.spoken()
    assert said == ("Enabled again: 1 schedule, 1 character chain row, 1 Autopilot day, 1 Before or After list step. "
                    "What they named is there again: plan Night, script Chores.")
    assert back.left == 0 and list(lost.entries(sched, LATER)) == []
    assert got(sched, sid)["history"][-1]["outcome"] == "enabled"
    again, _listing = lost.restore(sched, LATER)
    assert again.total() == 0                                              # and nothing more the second time


def test_another_name_enables_nothing(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Night")["id"]
    delete("plan", "Night", sched)
    make_plan("Dawn")
    assert lost.restore(sched, LATER)[0].total() == 0 and got(sched, sid)["enabled"] is False


def test_what_the_player_repaired_is_not_touched_again(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Night")["id"]
    delete("plan", "Night", sched)
    sched.set_enabled(sid, True, NOW)                        # the player turned it on in the Schedules window
    assert schedule.LOST not in got(sched, sid)
    sched.set_enabled(sid, False, NOW)                       # ... then off again, as their own choice
    make_plan("Night")
    assert lost.restore(sched, LATER)[0].total() == 0 and got(sched, sid)["enabled"] is False


def test_an_edit_that_leaves_it_off_keeps_the_pointer_until_it_is_repaired(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    make_plan("Dawn")
    sid = add(sched, "plan:Night")["id"]
    delete("plan", "Night", sched)
    fields = {"item": "plan:Night", "character": HERO, "repeat": schedule.DAILY, "time": "07:45", "enabled": False,
              "date": "", "days": []}
    sched.update(sid, fields, LATER)                         # only the time was changed, the plan is still missing
    s = got(sched, sid)
    assert s["time"] == "07:45" and s[schedule.LOST] == "plan:Night" and not s["enabled"]
    assert [e.owner for e in lost.entries(sched, LATER)] == [sid]
    sched.update(sid, {**fields, "item": "plan:Dawn"}, LATER)   # pointed at one that is there, but left off on purpose
    assert schedule.LOST not in got(sched, sid) and not got(sched, sid)["enabled"]
    sched.update(sid, {**fields, "item": "plan:Dawn", "enabled": True}, LATER)
    assert got(sched, sid)["enabled"] is True
    other = add(sched, "plan:Dawn")["id"]
    plans.delete("Dawn")
    lost.disable("plan", "Dawn", uses.found("plan", "Dawn", scheduler=sched), sched, NOW)
    sched.update(other, {**fields, "item": "plan:Dawn", "enabled": True}, LATER)         # turned on by the edit
    assert schedule.LOST not in got(sched, other) and got(sched, other)["enabled"] is True


def test_a_script_name_survives_an_edit_that_only_changes_the_time(sched: schedule.Scheduler) -> None:
    by_hand = os.path.join(paths.SCRIPTS, "ma.v2.mwf")
    Path(by_hand).write_text("# x\n", encoding="utf-8")
    sid = add(sched, "script:ma.v2")["id"]
    refs = uses.found("script", "ma.v2", scheduler=sched)
    os.remove(by_hand)
    lost.disable("script", "ma.v2", refs, sched, NOW)
    saved = schedule.item_of(got(sched, sid))                   # what the Schedules window offers: ("script", "ma_v2")
    sched.update(sid, {"item": "%s:%s" % saved, "time": "08:00", "enabled": False}, LATER)
    assert got(sched, sid)[schedule.LOST] == "script:ma.v2"


def test_a_once_schedule_whose_day_has_passed_is_not_enabled_by_the_name(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Night", repeat=schedule.ONCE, date="2026-12-23")["id"]
    delete("plan", "Night", sched)
    make_plan("Night")
    far = dt.datetime(2026, 12, 30, 9, 0)                      # (its day is over)
    back, listing = lost.restore(sched, far)
    assert back.total() == 0 and back.blocked == 1 and "Some schedules stay disabled" in back.spoken()
    assert not got(sched, sid)["enabled"] and got(sched, sid)[schedule.LOST] == "plan:Night"
    assert listing[0].blocked and "never runs again" in listing[0].line
    error = lost.turn_on(list(listing), sched, far)
    assert error.total() == 0 and error.blocked == 1


def test_a_schedule_that_stays_disabled_is_said_when_it_comes_up_and_not_at_every_look(
        sched: schedule.Scheduler) -> None:
    """The window looks at every change of the lists and at every step of a chain: the same sentence must not
    be spoken each time."""
    make_plan("Night")
    sid = add(sched, "plan:Night", repeat=schedule.ONCE, date="2026-12-23")["id"]
    delete("plan", "Night", sched)
    make_plan("Night")
    far = dt.datetime(2026, 12, 30, 9, 0)
    first, _listing = lost.restore(sched, far)
    assert first.blocked == 1 and first.spoken().startswith("Some schedules stay disabled")
    assert first.standing == {lost.BLOCKED + sid} and first.left == 1
    for _look in range(3):
        again, _listing = lost.restore(sched, far, first.standing)
        assert again.blocked == 0 and again.spoken() == "" and again.left == 1       # (still listed, still counted)
        assert again.standing == first.standing
    # a second one that gets stuck later is the only news
    other = add(sched, "plan:Night", BOB, repeat=schedule.ONCE, date="2026-12-24")["id"]
    plans.delete("Night")
    lost.disable("plan", "Night", uses.found("plan", "Night", scheduler=sched), sched, NOW)
    make_plan("Night")
    news, _listing = lost.restore(sched, far, first.standing)
    assert news.blocked == 1 and news.standing == {lost.BLOCKED + sid, lost.BLOCKED + other}
    # one the player changed the day of is on again, and is not standing any more
    sched.update(sid, {"item": "plan:Night", "character": HERO, "repeat": schedule.DAILY, "time": "06:30",
                       "enabled": True, "date": "", "days": []}, far)
    left, _listing = lost.restore(sched, far, news.standing)
    assert left.standing == {lost.BLOCKED + other} and left.blocked == 0 and left.left == 1
    # a new start of the app says it again
    assert lost.restore(sched, far)[0].blocked == 1


def test_a_failure_to_enable_again_is_said_once_while_it_lasts(sched: schedule.Scheduler,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Night")["id"]
    delete("plan", "Night", sched)
    make_plan("Night")

    real, locked = sched.turn_on_found, [True]

    def maybe_refuse(*a: Any, **k: Any) -> Any:
        if locked[0]:
            raise OSError("locked")
        return real(*a, **k)
    monkeypatch.setattr(sched, "turn_on_found", maybe_refuse)
    first, _listing = lost.restore(sched, LATER)
    assert first.total() == 0 and first.left == 1
    assert first.spoken() == "Couldn't change the schedules: locked"
    again, _listing = lost.restore(sched, LATER, first.standing)
    assert again.failed == [] and again.spoken() == "" and again.left == 1       # tried again, said once
    locked[0] = False
    fixed, _listing = lost.restore(sched, LATER, again.standing)
    assert fixed.schedules == 1 and fixed.left == 0 and fixed.standing == frozenset()
    assert got(sched, sid)["enabled"] is True


def test_what_is_left_is_counted_from_a_fresh_look_not_by_taking_the_repaired_from_the_list(
        sched: schedule.Scheduler) -> None:
    """Two steps naming one script are two steps changed and one line of the list: the other disabled item is
    still there."""
    make_plan("Night")
    write_script("Chores")
    sid = add(sched, "plan:Night")["id"]
    settings.save_profile(HERO, lists(before=[step_row("script:Chores"), step_row("script:Chores")]))
    delete("plan", "Night", sched)
    delete("script", "Chores", sched)
    assert len(lost.entries(sched, LATER)) == 2
    write_script("Chores")                                                    # only the script is back
    back, _listing = lost.restore(sched, LATER)
    assert back.steps == 2 and back.schedules == 0
    assert back.left == 1                                                     # the schedule of the missing plan
    assert not got(sched, sid)["enabled"]
    make_plan("Night")
    assert lost.restore(sched, LATER)[0].left == 0


def test_a_failed_repair_leaves_what_it_could_not_do_counted(sched: schedule.Scheduler,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    make_plan("Night")
    write_script("Chores")
    add(sched, "plan:Night")
    settings.save_profile(HERO, lists(before=[step_row("script:Chores")]))
    delete("plan", "Night", sched)
    delete("script", "Chores", sched)
    make_plan("Night")
    write_script("Chores")
    def refuse(*_a: Any, **_k: Any) -> Any:
        raise OSError("locked")
    monkeypatch.setattr(sched, "turn_on_found", refuse)
    back, _listing = lost.restore(sched, LATER)
    assert (back.steps, back.schedules, back.left) == (1, 0, 1)               # the step is on, the schedule is not


def test_a_waiting_occurrence_is_dropped_and_never_made_up(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Night")["id"]
    sched.waiting[sid] = "the game is busy"
    delete("plan", "Night", sched)
    assert sid not in sched.waiting
    started: list[Any] = []
    assert sched.tick(NOW + dt.timedelta(days=2), lambda s, due: started.append(s) or (schedule.STARTED, "")) == []
    assert started == []
    make_plan("Night")
    lost.restore(sched, NOW + dt.timedelta(days=3))
    assert started == [] and got(sched, sid)["handled"] == schedule.stamp(NOW + dt.timedelta(days=3))
    assert sched.tick(NOW + dt.timedelta(days=3, minutes=1), lambda s, due: started.append(s) or (schedule.STARTED, "")) == []


def test_the_live_scheduler_keeps_what_was_disabled_through_later_saves(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Night")["id"]
    delete("plan", "Night", sched)
    sched.ended(sid, "2026-12-22 06:30", "finished", "ok", LATER)
    sched.tick(LATER, lambda s, due: (schedule.STARTED, ""))
    sched.save()
    mine = schedule.Scheduler(schedule.SCHEDULES)
    assert not got(mine, sid)["enabled"] and got(mine, sid)[schedule.LOST] == "plan:Night"


def test_a_schedule_only_the_live_list_knows_is_found_and_disabled(sched: schedule.Scheduler) -> None:
    """A failed save leaves schedules in memory only: what is asked is the live list, not the file."""
    make_plan("Night")
    on_disk = add(sched, "plan:Night")["id"]
    fresh = schedule.clean({"id": "mem1", "item": "plan:Night", "character": BOB, "repeat": "daily", "time": "07:00",
                            "date": "", "days": [], "enabled": True, "handled": "2026-12-22 10:00", "history": []})
    assert fresh is not None
    sched.items.append(fresh)
    sched.dirty = True
    assert sorted(r.owner for r in uses.found("plan", "Night", scheduler=sched)) == sorted([on_disk, "mem1"])
    assert [r.owner for r in uses.found("plan", "Night")] == [on_disk]          # the file alone doesn't know it
    res = delete("plan", "Night", sched)
    assert res.schedules == 2 and not got(sched, "mem1")["enabled"]


def test_a_schedule_file_that_could_not_be_read_at_the_start_is_read_again(monkeypatch: pytest.MonkeyPatch) -> None:
    make_plan("Night")
    first = schedule.Scheduler(schedule.SCHEDULES)
    sid = add(first, "plan:Night")["id"]
    real = schedule.read

    def locked(path: str = schedule.SCHEDULES) -> list[dict[str, Any]]:
        raise OSError("held by another program")
    monkeypatch.setattr(schedule, "read", locked)
    second = schedule.Scheduler(schedule.SCHEDULES)
    assert second.unread is not None and second.items == []
    found = uses.found("plan", "Night", scheduler=second)
    assert list(found) == [] and found.unreadable == [uses.SCHEDULE]           # said, never "nothing names it"
    assert "Couldn't look in: the schedules" in uses.question("Delete it?", found)
    monkeypatch.setattr(schedule, "read", real)
    assert [r.owner for r in uses.found("plan", "Night", scheduler=second)] == [sid]


# ---------------------------------------------------------------- the question
def test_the_question_says_what_will_be_disabled_and_what_stays(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    add(sched, "plan:Night")
    add(sched, "plan:Night", BOB, enabled=False)
    asked = uses.question("Delete Night? This can't be undone.", uses.found("plan", "Night", scheduler=sched))
    assert asked.startswith("Delete Night? This can't be undone.\n\nThese will be disabled, not deleted:\n"
                            "the schedule of Hero, every day at 06:30\n\n")
    assert "These stay as they are (already disabled, or still working without it):\nthe schedule of Bob" in asked
    assert asked.endswith("Run, Disabled items lists them.")
    assert "Make it again with the same name and what was disabled is enabled again by itself" in asked


def test_a_long_list_is_cut_and_counted_in_each_group(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    for n in range(uses.MOST + 3):
        add(sched, "plan:Night", "C%d\x1fS1\x1f%d" % (n, n))
    asked = uses.question("Delete it?", uses.found("plan", "Night", scheduler=sched))
    assert "and 3 more" in asked and asked.count("\n") < 20
    assert len(uses.of("plan", "Night")) == uses.MOST + 1


# ---------------------------------------------------------------- the list
def test_keeping_it_off_lets_go_of_the_mark_and_stops_listing_it(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Night")["id"]
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    settings.save_profile(BOB, {"autopilot_plan": "plan:Night"})
    delete("plan", "Night", sched)
    listing = lost.entries(sched, LATER)
    assert [e.where for e in listing] == [uses.SCHEDULE, uses.CHAIN, uses.AUTOPILOT]
    back = lost.keep_off(listing, sched, LATER)
    assert back.total() == 0
    assert not got(sched, sid)["enabled"] and schedule.LOST not in got(sched, sid)
    # a row and a day have no switch of their own: neither can be "kept off" (without its mark the day would be
    # listed as "not disabled", though its daily start is off), so both stay listed as they were
    assert settings.load_profile(BOB)[lostmark.DAY_KEY] == "plan:Night"
    assert [(e.where, e.group) for e in lost.entries(sched, LATER)] == [(uses.CHAIN, 1), (uses.AUTOPILOT, 1)]
    make_plan("Night")
    back, _listing = lost.restore(sched, LATER)
    assert (back.chain, back.days) == (1, 1) and not got(sched, sid)["enabled"]


def test_a_day_has_no_switch_so_keeping_it_off_changes_nothing_and_it_stays_listed_as_disabled(
        sched: schedule.Scheduler) -> None:
    make_plan("Night")
    day = add(sched, "plan:Night")["id"]
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night", "autopilot_schedule": day})
    delete("plan", "Night", sched)
    listing = lost.entries(sched, LATER)
    assert [(e.where, e.group, lost.can_keep(e)) for e in listing] == [(uses.AUTOPILOT, 1, False)]
    assert "To drop the day, choose something else to farm with there." in listing[0].line
    assert lost.keep_off(listing, sched, LATER).total() == 0
    assert settings.load_profile(HERO)[lostmark.DAY_KEY] == "plan:Night"
    assert got(sched, day)[schedule.LOST] == "plan:Night" and not got(sched, day)["enabled"]
    after = lost.entries(sched, LATER)
    assert [(e.where, e.group) for e in after] == [(uses.AUTOPILOT, 1)]          # (never "Not disabled")
    assert not any("Not disabled" in e.line for e in after)
    # what it can be: repaired (another plan), or dropped by choosing something else to farm
    p = settings.load_profile(HERO)
    p["autopilot_farm"] = "best"
    settings.save_profile(HERO, p)
    lost.restore(sched, LATER)
    assert lostmark.DAY_KEY not in settings.load_profile(HERO)                    # the stale mark is let go
    assert [(e.where, e.group) for e in lost.entries(sched, LATER)] == [(uses.SCHEDULE, 1)]   # its daily start, still off


def test_choosing_another_points_it_there_and_enables_it(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    make_plan("Dawn")
    sid = add(sched, "plan:Night")["id"]
    chain.save([chain.Row(HERO, "plan", "Night"), chain.Row(BOB, "gather")], "stay")
    settings.save_profile(BOB, {"autopilot_plan": "plan:Night", "autopilot_schedule": add(sched, "plan:Night")["id"],
                                **lists(before=[step_row("script:Chores")])})
    write_script("Chores")
    write_script("Errands")
    delete("plan", "Night", sched)
    delete("script", "Chores", sched)
    listing = list(lost.entries(sched, LATER))
    assert [e.where for e in listing] == [uses.SCHEDULE, uses.CHAIN, uses.AUTOPILOT, uses.LIST]
    assert lost.choices(listing[0]) == ["plan:Dawn"] and lost.choices(listing[3]) == ["script:Errands"]
    back = lost.repoint(listing[:3], "plan:Dawn", sched, LATER)
    assert (back.schedules, back.chain, back.days) == (1, 1, 1)
    assert got(sched, sid)["item"] == "plan:Dawn" and got(sched, sid)["enabled"] is True
    assert chain.load()[0][0] == chain.Row(HERO, "plan", "Dawn")
    assert settings.load_profile(BOB)["autopilot_plan"] == "plan:Dawn"
    assert all(s["enabled"] for s in sched.items)                                # the day's schedule too
    assert lost.repoint([listing[3]], "script:Errands", sched, LATER).steps == 1
    row = rows_of(BOB)[0]
    assert (row["action"], row["enabled"], lostmark.KEY in row) == ("script:Errands", True, False)


def test_what_is_on_and_names_something_missing_is_listed_apart(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    sid = add(sched, "plan:Gone")["id"]                                          # an older version, or a hand-deleted plan
    add(sched, "script:Gone2", BOB, enabled=False)                               # off: the player's own
    chain.save([chain.Row(HERO, "plan", "Gone"), chain.Row(BOB, "plan", "Night")], "stay")
    settings.save_profile(HERO, dict({"autopilot_plan": "plan:Gone"}, **lists(
        before=[step_row("script:Gone3"), step_row("script:Gone4", enabled=False)])))
    write_script("Morning", "keyboard_profile 'Nobody has this'\n")
    write_script("Evening", "keyboard_profile 'Nobody has this'\nkeyboard_profile 'Held'\n")
    keyboard.store(HERO, "all", "Held", keyboard.Profile(phrases={1: "x"}).model_dump(mode="json"))
    listing = lost.entries(sched, LATER)
    assert all(e.group == 2 for e in listing)
    assert sorted((e.where, e.lost) for e in listing) == sorted([
        (uses.SCHEDULE, "plan:Gone"), (uses.CHAIN, "plan:Gone"), (uses.AUTOPILOT, "plan:Gone"),
        (uses.LIST, "script:Gone3"), (uses.SCRIPT_FILE, "keyboard:Nobody has this"),
        (uses.SCRIPT_FILE, "keyboard:Nobody has this")])
    assert sorted(e.owner for e in listing if e.where == uses.SCRIPT_FILE) == ["Evening", "Morning"]
    assert any("Not disabled: the schedule of Hero" in e.line and "plan Gone, which doesn't exist" in e.line for e in listing)
    assert any("the script Morning names keyboard profile Nobody has this, which no character has" in e.line
               for e in listing)
    assert lost.turn_on(listing, sched, LATER).total() == 0                      # nothing there to enable again
    fixed = lost.repoint([e for e in listing if e.where == uses.SCHEDULE], "plan:Night", sched, LATER)
    assert fixed.schedules == 1 and got(sched, sid)["item"] == "plan:Night"


def test_a_shared_keyboard_file_that_cannot_be_read_names_no_script_as_missing_something(
        monkeypatch: pytest.MonkeyPatch, sched: schedule.Scheduler) -> None:
    write_script("Morning", "keyboard_profile 'Mounts'\n")
    settings.save_profile(HERO, {})
    assert [e.owner for e in lost.entries(sched, NOW)] == ["Morning"]            # nobody has it
    monkeypatch.setattr(keyboard, "shared_readable", lambda: False)
    assert list(lost.entries(sched, NOW)) == []                                  # (the file can't be read: nothing is claimed)


def test_a_plans_folder_that_cannot_be_read_names_nothing_as_missing(monkeypatch: pytest.MonkeyPatch,
                                                                     sched: schedule.Scheduler) -> None:
    add(sched, "plan:Gone")

    def broken() -> list[str]:
        raise OSError("no folder")
    monkeypatch.setattr(plans, "names", broken)
    assert list(lost.entries(sched, NOW)) == []


def test_an_edited_step_that_names_something_else_drops_its_stale_mark(sched: schedule.Scheduler) -> None:
    write_script("Chores")
    settings.save_profile(HERO, lists(before=[step_row("script:Chores")]))
    delete("script", "Chores", sched)
    rows = rows_of(HERO)
    rows[0]["action"] = "restock"                              # changed by hand to another action, mark left behind
    settings.save_profile(HERO, lists(before=rows))
    back, listing = lost.restore(sched, LATER)
    assert list(listing) == [] and lostmark.KEY not in rows_of(HERO)[0] and back.total() == 0


def test_a_mark_the_day_no_longer_means_is_dropped(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night"})
    delete("plan", "Night", sched)
    p = settings.load_profile(HERO)
    p["autopilot_plan"] = "plan:Dawn"                          # the player chose another plan some other way
    settings.save_profile(HERO, p)
    assert lost.day_lost(settings.load_profile(HERO), [("plan", "Night")]) == ""
    lost.restore(sched, LATER)
    assert lostmark.DAY_KEY not in settings.load_profile(HERO)


# ---------------------------------------------------------------- what the chain asks
def test_the_chain_reads_a_day_as_gone_only_while_its_plan_is() -> None:
    p = dict(settings.load_profile(HERO), autopilot_plan="plan:Night", **{lostmark.DAY_KEY: "plan:Night"})
    assert lost.day_lost(p, []) == "plan:Night"
    assert lost.day_lost(p, [("plan", "Night")]) == ""
    assert lost.day_lost(dict(p, autopilot_farm="best"), []) == ""
    assert lost.day_dead(dict(p, **{lostmark.DAY_KEY: ""}), HERO, []) is True
    assert lost.day_dead(dict(p, autopilot_farm="best"), HERO, []) is False
    assert lost.day_dead(dict(p, autopilot_plan=""), HERO, []) is False              # (none named: not "missing")
    assert lost.day_dead(dict(p, autopilot_plan=""), HERO, [], named=False) is True  # ... but nothing to run
    assert lost.day_dead(dict(p, autopilot_plan="", autopilot_farm="best"), HERO, [], named=False) is False


def test_the_spoken_reminder_counts_what_is_left() -> None:
    assert lost.reminder(1) == "One item is disabled: Run, Disabled items lists it."
    assert lost.reminder(3) == "3 items are disabled: Run, Disabled items lists them."


# ---------------------------------------------------------------- the schedule file itself
def test_the_scheduler_methods_put_everything_back_when_the_save_fails(sched: schedule.Scheduler,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    sid = add(sched, "plan:Night")["id"]
    before = jsonio.read(schedule.SCHEDULES)

    def refuse(*_a: object, **_k: object) -> None:
        raise OSError("locked")
    monkeypatch.setattr(schedule, "save", refuse)
    with pytest.raises(OSError):
        sched.turn_off_lost([sid], NOW)
    assert got(sched, sid)["enabled"] is True and schedule.LOST not in got(sched, sid)
    got(sched, sid)["enabled"] = False
    got(sched, sid)[schedule.LOST] = "plan:Night"
    with pytest.raises(OSError):
        sched.turn_on_found([sid], LATER)
    assert got(sched, sid)["enabled"] is False and got(sched, sid)[schedule.LOST] == "plan:Night"
    with pytest.raises(OSError):
        sched.keep_off([sid])
    assert got(sched, sid)[schedule.LOST] == "plan:Night"
    with pytest.raises(OSError):
        sched.retarget({sid: "plan:Dawn"}, LATER, enable=True)
    assert got(sched, sid)["item"] == "plan:Night" and got(sched, sid)["enabled"] is False
    assert jsonio.read(schedule.SCHEDULES) == before


def test_history_says_disabled_and_enabled_again_without_a_due_time(sched: schedule.Scheduler) -> None:
    from unclefarmer.gui import schedules as window
    make_plan("Night")
    sid = add(sched, "plan:Night")["id"]
    delete("plan", "Night", sched)
    make_plan("Night")
    lost.restore(sched, LATER)
    text = window.history_text(got(sched, sid))
    assert "enabled again" in text and "disabled - the plan Night was deleted" in text
    assert "(due" not in text.replace("(due )", "")                           # (these are not occurrences)
    assert "never again" not in window.when_next(got(sched, sid), LATER)
    delete("plan", "Night", sched)
    assert window.when_next(got(sched, sid), LATER) == "disabled: plan Night was deleted"
    assert lost.thing("keyboard:Mounts") == "keyboard profile Mounts"


# ---------------------------------------------------------------- renaming: what names the old name follows
def rename(kind: str, old: str, new: str, sched: schedule.Scheduler | None) -> lost.Followed:
    """The way the dialogs do it: ask what names the old name, rename the file, make what named it follow."""
    refs = uses.found(kind, old, scheduler=sched)
    if kind == "plan":
        plans.save(dict(plans.PLAN_DEFAULTS, name=new, spots=[]))
        plans.delete(old)
    else:
        write_script(new)
        os.remove(plans.script_path(old))
    return lost.follow(kind, old, new, refs, sched, NOW)


def test_a_renamed_plan_is_followed_by_everything_that_named_it(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    on = add(sched, "plan:Night")["id"]
    off = add(sched, "plan:night", BOB, enabled=False)["id"]               # (the player's own: it stays off)
    day = add(sched, "plan:Night")["id"]
    chain.save([chain.Row(HERO, "plan", "Night"), chain.Row(BOB, "plan", "Other")], "close")
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night", "autopilot_schedule": day})
    settings.save_profile(BOB, {"autopilot_plan": "plan:Night", "autopilot_how": "script"})
    write_script(autopilot.script_name(autopilot.DAY_SCRIPT, "Bob"), "farm map=1503\n")      # (a day that keeps running)
    res = rename("plan", "Night", "Dawn", sched)
    assert (res.schedules, res.chain, res.days, res.steps) == (2, 1, 2, 0)
    assert [got(sched, i)["item"] for i in (on, off, day)] == ["plan:Dawn"] * 3
    assert got(sched, on)["enabled"] and not got(sched, off)["enabled"] and got(sched, day)["enabled"]
    assert schedule.LOST not in got(sched, off) and len(got(sched, on)["history"]) == 0   # nothing was "disabled"
    assert [r.plan for r in chain.load()[0]] == ["Dawn", "Other"] and chain.load()[1] == "close"
    assert settings.load_profile(HERO)["autopilot_plan"] == "plan:Dawn"
    assert settings.load_profile(BOB)["autopilot_plan"] == "plan:Dawn"
    assert res.spoken("plan", "Night", "Dawn") == ("The plan Night is now called Dawn. What named Night names Dawn "
                                                   "now: 2 schedules, 1 character chain row, 2 Autopilot days.")
    assert uses.found("plan", "Night", scheduler=sched) == []                        # nothing names the old name now


def test_a_renamed_script_is_followed_by_the_schedules_and_the_steps_that_named_it(sched: schedule.Scheduler) -> None:
    write_script("Chores")
    sid = add(sched, "script:Chores")["id"]
    settings.save_profile(HERO, lists(before=[step_row("script:Chores"), step_row("script:chores", enabled=False),
                                              step_row("script:Other")], after=[step_row("script:Chores")]))
    res = rename("script", "Chores", "Errands", sched)
    assert (res.schedules, res.steps) == (1, 3) and got(sched, sid)["item"] == "script:Errands"
    assert [(r["action"], r["enabled"]) for r in rows_of(HERO)] == [
        ("script:Errands", True), ("script:Errands", False), ("script:Other", True)]
    assert rows_of(HERO, "after")[0]["action"] == "script:Errands"


def test_what_a_deletion_disabled_is_not_followed_by_a_rename_of_something_else(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    make_plan("Other")
    sid = add(sched, "plan:Night")["id"]
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    delete("plan", "Night", sched)                                           # disabled, with its marks
    write_script("Night")
    res = rename("script", "Night", "Dawn", sched)                          # (a script of that name, another thing)
    assert res.total() == 0 and got(sched, sid)[schedule.LOST] == "plan:Night" and chain.load()[0][0].lost
    # a plan renamed to that name later makes what was disabled for it come back
    make_plan("Moon")
    rename("plan", "Moon", "Night", sched)
    assert lost.restore(sched, LATER)[0].schedules == 1 and got(sched, sid)["enabled"]


def test_renaming_there_and_back_leaves_the_files_as_they_were(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    add(sched, "plan:Night")
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    settings.save_profile(HERO, {"autopilot_plan": "plan:Night"})
    before = [Path(p).read_bytes() for p in (schedule.SCHEDULES, chain.CHAIN_FILE)]
    day = settings.load_profile(HERO)["autopilot_plan"]
    assert rename("plan", "Night", "Dawn", sched).total() == 3
    assert rename("plan", "Dawn", "Night", sched).total() == 3
    assert [Path(p).read_bytes() for p in (schedule.SCHEDULES, chain.CHAIN_FILE)] == before
    assert settings.load_profile(HERO)["autopilot_plan"] == day


def test_a_rename_with_nothing_naming_it_says_nothing(sched: schedule.Scheduler) -> None:
    make_plan("Night")
    res = rename("plan", "Night", "Dawn", sched)
    assert res.total() == 0 and res.spoken("plan", "Night", "Dawn") == ""


def test_a_rename_that_cannot_be_followed_in_one_place_is_said_and_the_others_follow(
        sched: schedule.Scheduler, monkeypatch: pytest.MonkeyPatch) -> None:
    make_plan("Night")
    add(sched, "plan:Night")
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")
    refs = uses.found("plan", "Night", scheduler=sched)
    plans.delete("Night")
    res = lost.follow("plan", "Night", "Dawn", refs, None, NOW)           # no schedule list to change
    assert res.chain == 1 and res.schedules == 0 and "Couldn't change the schedules" in res.spoken("plan", "Night", "Dawn")
    assert chain.load()[0][0].plan == "Dawn"
