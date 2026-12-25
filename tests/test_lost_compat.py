# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""The marks left by a deleted plan, script or keyboard profile are NEW, optional keys (lostmark.py): files without
them are read and written as they always were, files with them survive a load and a save, a version that doesn't know
them ignores them without harm, and nothing a newer version wrote in chain.json is lost when a row is disabled."""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import jsonio, lostmark, paths, schedule, settings
from unclefarmer.engine import chain, lost, plan as plans, profilecopy, triggers, uses

HERO = "Hero\x1fS1\x1f1"
BOB = "Bob\x1fS1\x1f2"
NOW = dt.datetime(2026, 12, 22, 12, 0)


@pytest.fixture(autouse=True)
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(schedule, "SCHEDULES", str(tmp_path / "schedules.json"))
    monkeypatch.setattr(chain, "CHAIN_FILE", str(tmp_path / "chain.json"))
    monkeypatch.setattr(settings, "profile_display", lambda key: key.split("\x1f")[0])


def raw(path: str) -> bytes:
    return Path(path).read_bytes()


def got(sched: schedule.Scheduler, sid: str) -> dict[str, Any]:
    s = sched.get(sid)
    assert s is not None
    return s


def step_row(action: str, enabled: bool = True, **more: Any) -> dict[str, Any]:
    return {"action": action, "delay": 0.0, "enabled": enabled, "deterministic": False, **more}


def test_files_without_a_mark_are_written_back_unchanged() -> None:
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sched.add({"item": "plan:Night", "character": HERO, "repeat": "daily", "time": "06:30", "date": "", "days": [],
               "enabled": True}, NOW)
    sched.add({"item": "script:Chores", "character": BOB, "repeat": "weekly", "time": "22:00", "date": "", "days": [1, 4],
               "enabled": False}, NOW)
    chain.save([chain.Row(HERO, "plan", "Night"), chain.Row(BOB, "autopilot"), chain.Row("Cy", "gather")], "close")
    settings.save_profile(HERO, {"trigger_sequences": {"before": {"steps": [step_row("script:Chores")]},
                                                      "after": {"steps": [step_row("restock", enabled=False)]}}})
    before = [raw(schedule.SCHEDULES), raw(chain.CHAIN_FILE), json.loads(raw(settings.profile_path(HERO)))["trigger_sequences"]]
    schedule.save(schedule.read(schedule.SCHEDULES), schedule.SCHEDULES)
    rows, end = chain.load()
    chain.save(rows, end)
    p = settings.load_profile(HERO)
    p["trigger_sequences"] = {stage: triggers.sequence(p, stage) for stage in triggers.STAGES}
    settings.save_profile(HERO, p)
    # (a profile is written whole with its defaults the first time it is saved; its lists are what must not change)
    assert [raw(schedule.SCHEDULES), raw(chain.CHAIN_FILE),
            json.loads(raw(settings.profile_path(HERO)))["trigger_sequences"]] == before
    assert triggers.sequence(p, "before")["steps"] == [step_row("script:Chores")]      # (no key it didn't have)


def test_a_mark_survives_a_load_and_a_save() -> None:
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = sched.add({"item": "plan:Night", "character": HERO, "repeat": "daily", "time": "06:30", "date": "", "days": [],
                     "enabled": True}, NOW)["id"]
    sched.turn_off_lost([sid], NOW)
    chain.save([chain.Row(HERO, "plan", "Night", "plan:Night"), chain.Row(BOB, "plan", "Dawn")], "stay")
    settings.save_profile(HERO, {lostmark.DAY_KEY: "plan:Night",
                                "trigger_sequences": {"before": {"steps": [
                                    step_row("script:Chores", enabled=False, lost_item="script:Chores")]}}})
    schedule.save(schedule.read(schedule.SCHEDULES), schedule.SCHEDULES)
    again = schedule.Scheduler(schedule.SCHEDULES)
    assert got(again, sid)[schedule.LOST] == "plan:Night" and got(again, sid)["enabled"] is False
    again.save()
    assert got(schedule.Scheduler(schedule.SCHEDULES), sid)[schedule.LOST] == "plan:Night"
    rows, end = chain.load()
    chain.save(rows, end)
    assert [r.lost for r in chain.load()[0]] == ["plan:Night", ""]
    p = settings.load_profile(HERO)
    settings.save_profile(HERO, dict(p, trigger_sequences={s: triggers.sequence(p, s) for s in triggers.STAGES}))
    p = settings.load_profile(HERO)
    assert p[lostmark.DAY_KEY] == "plan:Night"
    assert triggers.sequence(p, "before")["steps"] == [step_row("script:Chores", enabled=False, lost_item="script:Chores")]
    untouched = triggers.sequence(p, "after")["steps"]                           # (never written: the default list)
    assert untouched == triggers.sequence({}, "after")["steps"] and untouched
    assert all(lostmark.KEY not in s for s in untouched)


def test_an_older_reader_ignores_the_mark_safely() -> None:
    """What the version before this one did with these files: it knew only its own keys. A schedule stays off
    (as one the player turned off), a chain row and a step keep what they had. The older reader is a replica
    here, not the earlier code run: old_clean keeps the ten keys the earlier schedule.clean kept, and next_due is
    this version's (a change to either would not show in this test)."""
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sid = sched.add({"item": "plan:Night", "character": HERO, "repeat": "daily", "time": "06:30", "date": "", "days": [],
                     "enabled": True}, NOW)["id"]
    sched.turn_off_lost([sid], NOW)
    chain.save([chain.Row(HERO, "plan", "Night", "plan:Night")], "stay")

    def old_clean(entry: dict[str, Any]) -> dict[str, Any]:
        return {k: entry[k] for k in ("id", "item", "character", "repeat", "time", "date", "days", "enabled",
                                      "handled", "history")}
    on_disk = json.loads(raw(schedule.SCHEDULES))["schedules"][0]
    older = old_clean(on_disk)
    assert older["enabled"] is False and "lost_item" not in older
    assert older["item"] == "plan:Night" and older["time"] == "06:30" and older["handled"] == on_disk["handled"]
    assert schedule.next_due(older, NOW) is None                              # never started, as one turned off
    row = json.loads(raw(chain.CHAIN_FILE))["rows"][0]
    assert (row["profile"], row["do"], row["plan"]) == (HERO, "plan", "Night")      # the keys it reads are all there
    step = triggers.step("script:Chores", 0, False, False, "script:Chores")
    assert [step[k] for k in ("action", "delay", "enabled", "deterministic")] == ["script:Chores", 0.0, False, False]


def test_turning_off_a_chain_row_keeps_rows_and_keys_this_version_does_not_know() -> None:
    plans.save(dict(plans.PLAN_DEFAULTS, name="Night", spots=[]))
    jsonio.save(chain.CHAIN_FILE, {"format": 1, "end": "close", "future": {"a": 1},
                                   "rows": [{"profile": HERO, "do": "plan", "plan": "Night", "note": "mine"},
                                            {"profile": BOB, "do": "future", "what": 3},
                                            "a row that isn't a row"]}, indent=2)
    refs = uses.found("plan", "Night")
    plans.delete("Night")
    assert lost.disable("plan", "Night", refs, None, NOW).chain == 1
    got = json.loads(raw(chain.CHAIN_FILE))
    assert got["future"] == {"a": 1} and got["end"] == "close"
    assert got["rows"][0] == {"profile": HERO, "do": "plan", "plan": "Night", "note": "mine", "lost_item": "plan:Night"}
    assert got["rows"][1] == {"profile": BOB, "do": "future", "what": 3} and got["rows"][2] == "a row that isn't a row"
    plans.save(dict(plans.PLAN_DEFAULTS, name="Night", spots=[]))
    assert lost.restore(None, NOW)[0].chain == 1
    assert json.loads(raw(chain.CHAIN_FILE))["rows"][0] == {"profile": HERO, "do": "plan", "plan": "Night", "note": "mine"}


def test_a_chain_file_that_is_broken_is_never_written_over() -> None:
    Path(chain.CHAIN_FILE).write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        chain.edit_rows(lambda row: True)
    assert Path(chain.CHAIN_FILE).read_text(encoding="utf-8") == "{not json"
    assert not os.path.exists(chain.CHAIN_FILE + ".corrupt")                  # (no copy made for nothing, either)


def test_no_chain_is_no_row_to_change() -> None:
    assert chain.edit_rows(lambda row: True) == 0 and not os.path.exists(chain.CHAIN_FILE)


def test_the_autopilot_mark_is_never_exported_or_copied(tmp_path: Path) -> None:
    assert lostmark.DAY_KEY in settings.CHARACTER_SPECIFIC_PROFILE_KEYS
    settings.save_profile(HERO, {lostmark.DAY_KEY: "plan:Night", "autopilot_plan": "plan:Night"})
    target = tmp_path / "out.json"
    settings.export_profile(HERO, str(target))
    exported = json.loads(target.read_text(encoding="utf-8"))["settings"]
    assert lostmark.DAY_KEY not in exported and exported["autopilot_plan"] == "plan:Night"


def test_copying_the_lists_of_another_character_keeps_what_it_holds() -> None:
    theirs = {"trigger_sequences": {"before": {"steps": [
        step_row("script:Chores", enabled=False, lost_item="script:Chores"), step_row("restock")]}}}
    mine = {"trigger_sequences": {"before": {"steps": [step_row("sell_shards")]}}}
    replaced, put, same = profilecopy.steps(mine, theirs, "before", replace=True)
    assert replaced[0][lostmark.KEY] == "script:Chores" and (put, same) == (1, 0)
    added, count, _same = profilecopy.steps(mine, theirs, "before", replace=False)
    assert count == 1 and all(lostmark.KEY not in s for s in added)           # (a step that is off isn't added)


def test_old_schedules_and_chains_with_no_mark_load_as_before() -> None:
    Path(schedule.SCHEDULES).write_text(json.dumps({"format": 1, "schedules": [
        {"id": "a1", "item": "plan:Night", "character": HERO, "repeat": "daily", "time": "06:30", "date": "", "days": [],
         "enabled": False, "handled": None, "history": []}]}), encoding="utf-8")
    Path(chain.CHAIN_FILE).write_text(json.dumps({"format": 1, "end": "stay", "rows": [
        {"profile": HERO, "do": "plan", "plan": "Night"}]}), encoding="utf-8")
    assert schedule.read(schedule.SCHEDULES)[0]["enabled"] is False
    assert chain.load()[0] == [chain.Row(HERO, "plan", "Night")]
    assert paths.PROFILES                                                       # (the files above are the whole setup)
