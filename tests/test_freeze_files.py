"""The freeze of the file formats: what the app reads and writes, pinned, so that the work on
the engine and the windows can't lose or change a player's data without a test saying so.

For every kind of file the app keeps - the characters' profiles, settings.json, the plans, the scripts, the
schedules, the character chain, the transfer settings and state, the keyboard shortcuts, the results, the
runs to carry on, the learned files, the construction scan, the game restarts, the keyboard profiles, the
chat and sound-silencer settings, the messages' lists, the daily chores' list - this file builds the file
the way a player's comes (written by the app itself, written by an older version with keys missing, edited
in Notepad with a byte order mark and Windows line ends, written by a newer version with keys this one
doesn't know) and says what a load followed by a save may change.

The rules, kept in one sentence each where a file keeps to them:
  - a file the app wrote is a fixed point: read and saved again, it is the same bytes;
  - nothing a player's file holds is lost or renamed, but what a documented step brings up to date
    (the profile's upgrades, the defaults a profile is saved with);
  - the keys of a newer version stay: in every file the app writes again from its own model - the profiles,
    settings.json, the plans, and also the schedules, the chain, the transfer files, the market list and
    shortcuts.txt (their unknown keys, the rows they can't use, the player's own comments) - nothing a version
    didn't know is lost by saving it again, so a file the other interface or a newer version shares keeps
    what that one wrote (keepkeys.py; the cases are in test_keepkeys*.py as well).

The windows that edit these files are in test_freeze_windows.py."""

from __future__ import annotations

import copy
import json
import os
from typing import Any

import pytest

from freeze_support import BOM, differences, gained, key_order, parsed, put, raw
from unclefarmer import jsonio, lostmark, paths, schedule, settings, shortcuts, stats
from unclefarmer.engine import chain, plan as plans, resume, transfer

# What an old profile gains when it is read and saved, besides every default: the marks of the upgrade
# steps (settings.UPGRADES), each written once so that a step never runs twice.
UPGRADE_MARKS = {"potions_auto", "pet_potions_auto", "shard_lists", "sheet_quiet", "no_damage_quick",
                 "bag_really_full", "class_reach", "skip_before_ticked", "low_hp_defaults", "only_this_run_unticked",
                 "repair_smith", "end_hearthstone_off"}


def profile_file(character: str) -> str:
    return settings.profile_path(character)


def resave(character: str) -> None:
    """What a window's OK and a run's save do to a profile nobody changed: read it, save it."""
    settings.save_profile(character, settings.load_profile(character))


# ---------------------------------------------------------------- profiles
OLD_PROFILE: dict[str, Any] = {
    # keys every profile the app ever wrote has (settings.PROFILE_MARKS, settings.SAVED_PROFILE_KEYS), and a
    # few values of a version that knew far fewer settings: most keys are simply not there
    "attack_keys": ["j", "y"], "pk_mode": 2, "hp_key": "auto", "sheet_every": 600,
    "attack_gap": 0.5, "hp_potion": "Large Red Potion",
    "bag_rules": {"wolf fur": {"action": "sell", "keep": 3}},
    "restock": [{"item": "Large Red Potion", "to": 20}],
    # what a newer version wrote, that this one has never heard of
    "zz_newer_setting": {"nested": [1, 2, {"deep": True}], "text": "kept"},
    "aa_newer_flag": True,
}


def test_a_profile_the_app_wrote_is_a_fixed_point() -> None:
    """The first save of a new profile writes the defaults in their own order; from the next one the file is in
    the model's order (the settings' fields, then any key this version has no field for). Same values at each
    step, and from the second save on the same bytes."""
    resave("Hero")
    first = parsed(profile_file("Hero"))
    resave("Hero")
    second = raw(profile_file("Hero"))
    assert parsed(profile_file("Hero")) == first
    resave("Hero")
    resave("Hero")
    assert raw(profile_file("Hero")) == second


def test_an_identified_character_keeps_its_identity_and_stays_a_fixed_point() -> None:
    key = settings.character_profile("Hero", 7, "S1")
    resave(key)
    resave(key)
    second = raw(profile_file(key))
    assert parsed(profile_file(key))["_unclefarmer_character_identity"] == key
    resave(key)
    assert raw(profile_file(key)) == second
    assert os.path.basename(profile_file(key)) == "Hero--S1--7.json"


def test_an_old_profile_loses_nothing_and_gains_only_the_defaults_and_the_upgrade_marks() -> None:
    put(profile_file("Hero"), OLD_PROFILE)
    resave("Hero")
    after = parsed(profile_file("Hero"))
    assert differences(OLD_PROFILE, after) == []
    assert gained(OLD_PROFILE, after) - set(settings.PROFILE_DEFAULTS) == UPGRADE_MARKS
    for key in settings.PROFILE_DEFAULTS:                  # every setting is there, the player's or the default
        assert key in after


def test_the_keys_of_a_newer_version_stay_in_the_order_they_came() -> None:
    put(profile_file("Hero"), OLD_PROFILE)
    resave("Hero")
    first = parsed(profile_file("Hero"))
    unknown = {"zz_newer_setting", "aa_newer_flag"}
    assert key_order(first, unknown) == ["zz_newer_setting", "aa_newer_flag"]      # the file's order, not sorted
    assert first["zz_newer_setting"] == OLD_PROFILE["zz_newer_setting"]
    resave("Hero")
    assert key_order(parsed(profile_file("Hero"))) == key_order(first)               # and the order stays put


def test_an_old_profile_saved_twice_is_the_same_file_the_second_time() -> None:
    put(profile_file("Hero"), OLD_PROFILE)
    resave("Hero")
    once = raw(profile_file("Hero"))
    resave("Hero")
    assert raw(profile_file("Hero")) == once


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_a_profile_edited_in_notepad_reads_and_is_written_clean(bom: bool, crlf: bool) -> None:
    put(profile_file("Hero"), OLD_PROFILE, bom=bom, crlf=crlf)
    loaded = settings.load_profile("Hero")
    assert loaded["attack_gap"] == 0.5 and loaded["zz_newer_setting"] == OLD_PROFILE["zz_newer_setting"]
    settings.save_profile("Hero", loaded)
    written = raw(profile_file("Hero"))
    assert not written.startswith(BOM)                        # the mark is not kept: UTF-8 without one
    assert differences(OLD_PROFILE, parsed(profile_file("Hero"))) == []
    assert not os.path.exists(profile_file("Hero") + ".corrupt")


def test_the_lost_plan_marks_in_a_profile_survive() -> None:
    """The Autopilot day's lost-plan mark (a profile's own key) and a Triggers step turned off with its mark."""
    p = dict(OLD_PROFILE)
    p[lostmark.DAY_KEY] = "plan:Night"
    p["autopilot_farm"] = "plan"
    p["autopilot_plan"] = "Night"
    p["trigger_sequences"] = {
        "before": {"steps": [{"action": "script:Chores", "delay": 5.0, "enabled": False, "deterministic": True,
                              lostmark.KEY: "script:Chores"}]},
        "after": {"steps": [{"action": "keyboard:Mounts", "delay": 0.0, "enabled": False, "deterministic": False,
                             lostmark.KEY: "keyboard:Mounts"}]},
    }
    p["only_this_run"] = False
    p["gem_keep_arnebia"] = 12345
    put(profile_file("Hero"), p)
    resave("Hero")
    after = parsed(profile_file("Hero"))
    assert differences(p, after) == []
    assert after[lostmark.DAY_KEY] == "plan:Night"
    assert after["trigger_sequences"]["before"]["steps"][0][lostmark.KEY] == "script:Chores"
    resave("Hero")
    assert parsed(profile_file("Hero")) == after


def test_a_value_of_the_wrong_type_goes_back_to_its_default_and_nothing_else_does() -> None:
    p = dict(OLD_PROFILE, attack_gap="fast", fight_timeout=60.0)
    put(profile_file("Hero"), p)
    resave("Hero")
    after = parsed(profile_file("Hero"))
    assert after["attack_gap"] == settings.PROFILE_DEFAULTS["attack_gap"]
    assert differences({k: v for k, v in p.items() if k != "attack_gap"}, after) == []
    with open(profile_file("Hero") + ".corrupt", "rb") as f:               # the original is kept to look at
        assert json.loads(f.read())["attack_gap"] == "fast"


def test_a_broken_profile_is_kept_aside_whole_and_the_defaults_take_its_place() -> None:
    broken = put(profile_file("Hero"), '{"attack_keys": ["j"], "pk_mode": ', indent=None)
    loaded = settings.load_profile("Hero")
    assert loaded["attack_keys"] == settings.PROFILE_DEFAULTS["attack_keys"]
    assert raw(profile_file("Hero") + ".corrupt") == broken
    assert not os.path.exists(profile_file("Hero"))


def test_an_older_loader_reads_a_newer_profile_by_ignoring_what_it_does_not_know() -> None:
    """A newer version's file, seen from this one: the keys it knows are used, the others are kept."""
    newer = dict(OLD_PROFILE, **{"queue_of_things": [{"a": 1}], "pk_mode": 2})
    put(profile_file("Hero"), newer)
    loaded = settings.load_profile("Hero")
    assert loaded["queue_of_things"] == [{"a": 1}]
    assert loaded["pk_mode"] == 2


def test_a_legacy_name_only_profile_is_read_for_an_identified_character_and_left_as_it_was() -> None:
    legacy = put(profile_file("Hero"), OLD_PROFILE)
    key = settings.character_profile("Hero", 7, "S1")
    mine = settings.load_profile(key)
    assert mine["attack_gap"] == 0.5
    settings.save_profile(key, mine)
    assert raw(profile_file("Hero")) == legacy                  # the old file is never touched
    assert parsed(profile_file(key))["attack_gap"] == 0.5
    assert parsed(profile_file(key))["_unclefarmer_character_identity"] == key


def test_the_older_upgrades_still_bring_an_old_profile_up_to_date_once() -> None:
    old = {"attack_keys": ["j"], "pk_mode": 2, "hp_below": 80, "mp_below": 40, "hp_cooldown": 3.0,
           "pet": "Wolf", "fight_beast": True, "sell_shards": ["Fire Shard"], "xp_card_name": "",
           "panic_below": 25, "panic_after": 10, "attack_range": 7}
    put(profile_file("Hero"), old)
    resave("Hero")
    first = parsed(profile_file("Hero"))
    assert first["hp_below"] == "auto" and first["mp_below"] == "auto" and first["hp_cooldown"] == "auto"
    assert first["pets"] == [{"name": "Wolf", "use": True}] and first["fight_beast"] == "auto"
    assert first["bag_rules"]["fire shard"] == {"action": "sell", "keep": 0}
    assert first["attack_range"] == "auto" and first["panic_below"] == 30 and first["panic_after"] == 3.0
    for gone in ("pet", "sell_shards", "xp_card_name"):
        assert gone not in first
    resave("Hero")
    assert parsed(profile_file("Hero")) == first                       # once: the second save changes nothing


def test_a_profile_export_comes_back_the_same_through_an_import(tmp_path: Any) -> None:
    p = dict(OLD_PROFILE, scan={"class": "Hunter", "level": 50}, hearth_home="Town")
    put(profile_file("Hero"), p)
    out = str(tmp_path / "hero.unclefarmer-profile.json")
    settings.export_profile("Hero", out)
    name, imported = settings.read_profile_export(out)
    assert name == "Hero"
    assert "scan" not in imported and "hearth_home" not in imported       # what only this character has learnt
    assert differences({k: v for k, v in OLD_PROFILE.items()}, imported) == []
    settings.import_profile("Hero", imported)
    after = parsed(profile_file("Hero"))
    assert after["scan"] == p["scan"] and after["hearth_home"] == "Town"    # kept from the destination
    assert differences(OLD_PROFILE, after) == []


def test_a_whole_profile_file_is_accepted_as_an_import_with_a_bom(tmp_path: Any) -> None:
    path = str(tmp_path / "Bob.json")
    put(path, OLD_PROFILE, bom=True, crlf=True)
    name, imported = settings.read_profile_export(path)
    assert name == "Bob"
    assert imported["zz_newer_setting"] == OLD_PROFILE["zz_newer_setting"]


# ---------------------------------------------------------------- settings.json
OLD_SETTINGS: dict[str, Any] = {
    "language": "fr", "speak": False, "last_run": "plan:Night",
    "last_runs": {"Hero\x1fS1\x1f7": "plan:Night", "Bob": "script:Chores"},
    "chat_filters": [{"name": "Trade", "words": ["buy"], "action": "hide"}],
    "sound_silencer": [{"id": 12677, "name": "Ignition", "muted": True}],
    "pm_replies": "off", "pm_trusted": ["Bob"], "construction_lines": True,
    "zz_newer_setting": [1, 2, 3],
}


def test_settings_the_app_wrote_are_a_fixed_point() -> None:
    settings.save_app(settings.load_app())
    first = raw(paths.SETTINGS)
    settings.save_app(settings.load_app())
    assert raw(paths.SETTINGS) == first


def test_old_settings_lose_nothing_and_gain_only_the_defaults() -> None:
    put(paths.SETTINGS, OLD_SETTINGS)
    settings.save_app(settings.load_app())
    after = parsed(paths.SETTINGS)
    assert differences(OLD_SETTINGS, after) == []
    assert gained(OLD_SETTINGS, after) <= set(settings.APP_DEFAULTS)
    assert after["last_runs"] == OLD_SETTINGS["last_runs"] and after["sound_silencer"] == OLD_SETTINGS["sound_silencer"]
    assert key_order(after, {"zz_newer_setting"}) == ["zz_newer_setting"]


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_settings_edited_in_notepad_read_and_are_written_clean(bom: bool, crlf: bool) -> None:
    put(paths.SETTINGS, OLD_SETTINGS, bom=bom, crlf=crlf)
    settings.save_app(settings.load_app())
    assert not raw(paths.SETTINGS).startswith(BOM)
    assert differences(OLD_SETTINGS, parsed(paths.SETTINGS)) == []


def test_update_app_changes_the_keys_it_is_given_and_nothing_else() -> None:
    put(paths.SETTINGS, OLD_SETTINGS)
    settings.update_app({"daily_stop_at": "03:30"})
    after = parsed(paths.SETTINGS)
    assert after["daily_stop_at"] == "03:30"
    assert differences(OLD_SETTINGS, after) == []


def test_settings_with_a_value_of_the_wrong_type_keep_every_other_value() -> None:
    bad = dict(OLD_SETTINGS, results_every="often")
    put(paths.SETTINGS, bad)
    settings.save_app(settings.load_app())
    after = parsed(paths.SETTINGS)
    assert after["results_every"] == settings.APP_DEFAULTS["results_every"]
    assert differences({k: v for k, v in bad.items() if k != "results_every"}, after) == []
    assert os.path.exists(paths.SETTINGS + ".corrupt")


def test_the_settings_of_a_newer_version_are_read_with_what_this_one_knows() -> None:
    put(paths.SETTINGS, dict(OLD_SETTINGS, update_channel="dev", queue={"order": ["a", "b"]}))
    loaded = settings.load_app()
    assert loaded["update_channel"] == "dev" and loaded["queue"] == {"order": ["a", "b"]}


# ---------------------------------------------------------------- plans
OLD_PLAN: dict[str, Any] = {
    "name": "Night", "rotation": "round", "stop_after_minutes": 90, "drop_keep_minutes": 20,
    "end": {"how": "place", "map": 5121, "cell": [10, 12], "zz_end_extra": "kept"},
    "spots": [{"map": 5121, "minutes": 40, "kills": 0, "patrol": "points", "points": [[1, 2], [3, 4]],
               "nogo": [[5, 6, 3]], "only": "Wolf", "skip": "Boar", "elites": "avoid", "zz_spot_extra": {"a": 1}},
              {"map": 5281, "minutes": 30, "drop_minutes": 60, "area": [1, 2, 3, 4]}],
    "zz_newer_plan_key": ["x"],
}


def plan_file(name: str) -> str:
    return plans.path(name)


def test_a_plan_the_app_wrote_is_a_fixed_point() -> None:
    plans.save(dict(plans.PLAN_DEFAULTS, name="Night"))
    first = raw(plan_file("Night"))
    plans.save(plans.load("Night"))
    assert raw(plan_file("Night")) == first


def test_a_plan_loses_nothing_and_unknown_keys_stay_at_every_level() -> None:
    put(plan_file("Night"), OLD_PLAN)
    plans.save(plans.load("Night"))
    after = parsed(plan_file("Night"))
    assert differences(OLD_PLAN, after) == []
    assert after["end"]["zz_end_extra"] == "kept" and after["spots"][0]["zz_spot_extra"] == {"a": 1}
    assert after["zz_newer_plan_key"] == ["x"]
    assert gained(OLD_PLAN, after) <= set(plans.PLAN_DEFAULTS)
    assert after["spots"][1]["elites"] == "fight"                     # a spot gains what it didn't say
    once = raw(plan_file("Night"))
    plans.save(plans.load("Night"))
    assert raw(plan_file("Night")) == once


@pytest.mark.parametrize("bom, crlf", [(False, True), (True, False), (True, True)])
def test_a_plan_edited_in_notepad_loads_and_is_written_clean(bom: bool, crlf: bool) -> None:
    put(plan_file("Night"), OLD_PLAN, bom=bom, crlf=crlf)
    plans.save(plans.load("Night"))
    assert not raw(plan_file("Night")).startswith(BOM)
    assert differences(OLD_PLAN, parsed(plan_file("Night"))) == []


def test_a_plan_of_the_old_editor_becomes_spots_once() -> None:
    old = {"name": "Old", "steps": [{"map": 5121, "minutes": 30, "kills": 0}], "repeat": False, "finish": "hearthstone"}
    put(plan_file("Old"), old)
    plans.save(plans.load("Old"))
    first = parsed(plan_file("Old"))
    assert "steps" not in first and "repeat" not in first and "finish" not in first
    assert first["spots"][0]["map"] == 5121 and first["rotation"] == "once" and first["stop_after_minutes"] == 30
    plans.save(plans.load("Old"))
    assert parsed(plan_file("Old")) == first


def test_a_plan_export_comes_back_the_same_through_an_import(tmp_path: Any) -> None:
    put(plan_file("Night"), OLD_PLAN)
    out = str(tmp_path / "night.json")
    plans.export("Night", out)
    back = plans.read_import(out)
    assert differences(OLD_PLAN, back) == []
    plans.save(back)
    assert differences(OLD_PLAN, parsed(plan_file("Night"))) == []


def test_a_plain_plan_file_is_accepted_as_an_import_with_a_bom(tmp_path: Any) -> None:
    path = str(tmp_path / "plain.json")
    put(path, OLD_PLAN, bom=True, crlf=True)
    assert plans.read_import(path)["name"] == "Night"


def test_a_plan_with_a_name_the_files_cant_hold_keeps_its_name_inside() -> None:
    odd = dict(OLD_PLAN, name="Night: the long one?")
    plans.save(odd)
    assert os.path.basename(plan_file(odd["name"])) == "Night_ the long one_.json"
    assert plans.load(odd["name"])["name"] == "Night: the long one?"


def test_the_script_a_plan_becomes_is_pinned() -> None:
    """to_script is what a plan's Save as script and a run write: its lines are what the interpreter reads."""
    put(plan_file("Night"), OLD_PLAN)
    lines = plans.to_script(plans.load("Night")).splitlines()
    assert lines[0] == "# Night"
    assert "end_at 5121 at 10,12" in lines
    assert "keep_drop 20" in lines
    assert "stop_when minutes >= 90 : time limit reached" in lines
    assert any(line.startswith("farm map=5121") and "patrol=points" in line and 'only="Wolf"' in line
               and 'skip="Boar"' in line and "elites=avoid" in line for line in lines)
    assert any(line.startswith("farm map=5281") for line in lines)


# ---------------------------------------------------------------- scripts (.mwf)
SCRIPT = "# A script\nstop_when bag(\"Large Red Potion\") < 10 : out of potions\n\nrepeat\n  farm map=5121 minutes=30\nend\n"


def test_a_script_is_plain_text_and_names_map_to_files() -> None:
    path = plans.script_path("Chores")
    jsonio.save_text(path, SCRIPT)
    with open(path, encoding="utf-8") as f:
        assert f.read().replace("\r\n", "\n") == SCRIPT              # the system's line ends, nothing else added
    assert plans.script_names() == ["Chores"]
    assert plans.script_path("ma.v2") == os.path.join(paths.SCRIPTS, "ma_v2.mwf")      # a new name: made file-safe


def test_a_script_placed_by_hand_keeps_its_own_name() -> None:
    put(os.path.join(paths.SCRIPTS, "ma.v2.mwf"), SCRIPT)
    assert plans.script_names() == ["ma.v2"]
    assert plans.script_path("ma.v2") == os.path.join(paths.SCRIPTS, "ma.v2.mwf")      # a file already there: as it is


# ---------------------------------------------------------------- schedules
SCHEDULE_ROW: dict[str, Any] = {
    "id": "a1b2c3", "item": "plan:Night", "character": "Hero\x1fS1\x1f7", "repeat": "weekly", "time": "22:30",
    "date": "", "days": [0, 4], "enabled": True, "handled": "2026-12-20 22:30",
    "history": [{"due": "2026-12-20 22:30", "at": "2026-12-20 22:30", "outcome": "started", "detail": "ok"}]}
OFF_ROW: dict[str, Any] = dict(SCHEDULE_ROW, id="d4e5f6", item="script:Chores", repeat="daily", days=[],
                               enabled=False, **{lostmark.KEY: "script:Chores"})


def schedules_file() -> str:
    return os.path.join(os.path.dirname(paths.SETTINGS), "schedules.json")


def test_schedules_the_app_wrote_are_a_fixed_point() -> None:
    path = schedules_file()
    put(path, {"format": 1, "schedules": [SCHEDULE_ROW, OFF_ROW]})
    schedule.Scheduler(path).save()
    first = raw(path)
    schedule.Scheduler(path).save()
    assert raw(path) == first
    assert parsed(path) == {"format": 1, "schedules": [SCHEDULE_ROW, OFF_ROW]}      # every key, the mark too


def test_old_schedules_without_optional_keys_gain_them_and_lose_nothing() -> None:
    path = schedules_file()
    old = {"id": "a", "item": "plan:Night", "character": "Hero", "repeat": "daily", "time": "06:00"}
    put(path, {"schedules": [old]})
    schedule.Scheduler(path).save()
    after = parsed(path)["schedules"][0]
    assert differences(old, after) == []
    assert after == {**old, "date": "", "days": [], "enabled": True, "handled": None, "history": []}


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_schedules_edited_in_notepad_are_read_and_written_clean(bom: bool, crlf: bool) -> None:
    path = schedules_file()
    put(path, {"format": 1, "schedules": [SCHEDULE_ROW]}, bom=bom, crlf=crlf)
    assert schedule.read(path) == [SCHEDULE_ROW]
    schedule.Scheduler(path).save()
    assert not raw(path).startswith(BOM)
    assert parsed(path)["schedules"] == [SCHEDULE_ROW]


def test_the_keys_of_a_newer_version_stay_in_the_schedules_when_this_one_saves() -> None:
    """A schedule keeps the keys this version doesn't know (schedule.clean puts them after its own), and so does
    the file (after "format" and "schedules"), and an entry it can't use stays where it was. The lost_item mark is
    the one key of an entry this version drops on purpose (an entry that is on carries none)."""
    path = schedules_file()
    unusable = dict(SCHEDULE_ROW, id="z", repeat="monthly", zz_every=3)
    put(path, {"format": 1, "zz": 5, "schedules": [dict(SCHEDULE_ROW, zz_extra=7), unusable, "text"]})
    schedule.Scheduler(path).save()
    assert parsed(path) == {"format": 1, "schedules": [dict(SCHEDULE_ROW, zz_extra=7), unusable, "text"], "zz": 5}
    assert list(parsed(path)["schedules"][0]) == list(SCHEDULE_ROW) + ["zz_extra"] and list(parsed(path)) == [
        "format", "schedules", "zz"]
    assert [s["id"] for s in schedule.read(path)] == ["a1b2c3"]            # (the other is never loaded or run)


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_a_newer_schedules_file_edited_in_notepad_is_written_clean_with_every_key_and_saved_twice_the_same(
        bom: bool, crlf: bool) -> None:
    path = schedules_file()
    newer = {"format": 2, "zz": [1], "schedules": [dict(SCHEDULE_ROW, zz_extra={"a": 1}), OFF_ROW]}
    put(path, newer, bom=bom, crlf=crlf)
    schedule.Scheduler(path).save()
    first = raw(path)
    assert not first.startswith(BOM) and parsed(path) == newer
    schedule.Scheduler(path).save()
    assert raw(path) == first


def test_a_schedule_that_cant_be_used_costs_only_itself() -> None:
    path = schedules_file()
    broken = {"id": "x", "item": "no colon", "character": "Hero", "repeat": "daily", "time": "06:00"}
    put(path, {"schedules": [SCHEDULE_ROW, broken, "not an object", dict(SCHEDULE_ROW, id="late", time="25:99")]})
    assert [s["id"] for s in schedule.read(path)] == ["a1b2c3"]


def test_a_mark_on_an_enabled_schedule_is_not_kept() -> None:
    """lost_item is only ever on a schedule that is off (a schedule turned back on has dropped it)."""
    path = schedules_file()
    put(path, {"schedules": [dict(SCHEDULE_ROW, **{lostmark.KEY: "plan:Night"})]})
    assert lostmark.KEY not in schedule.read(path)[0]


def test_a_schedule_keeps_only_its_last_fifty_history_entries() -> None:
    path = schedules_file()
    history = [{"due": "2026-12-%02d 06:00" % (1 + i % 28), "at": "x", "outcome": "started", "detail": str(i)}
               for i in range(60)]
    put(path, {"schedules": [dict(SCHEDULE_ROW, history=history)]})
    assert schedule.read(path)[0]["history"] == history[-schedule.HISTORY_KEEP:]


def test_scheduler_edits_keep_every_other_schedule_as_it_was() -> None:
    import datetime as dt
    path = schedules_file()
    put(path, {"format": 1, "schedules": [SCHEDULE_ROW, OFF_ROW]})
    sch = schedule.Scheduler(path)
    now = dt.datetime(2026, 12, 21, 12, 0)
    sch.set_enabled("a1b2c3", False, now)
    after = parsed(path)["schedules"]
    assert after[1] == OFF_ROW
    assert after[0]["enabled"] is False and after[0]["history"][:1] == SCHEDULE_ROW["history"]
    assert {k: v for k, v in after[0].items() if k not in ("enabled", "history", "handled")} == {
        k: v for k, v in SCHEDULE_ROW.items() if k not in ("enabled", "history", "handled")}


# ---------------------------------------------------------------- the character chain
CHAIN_FILE_ROWS: dict[str, Any] = {"format": 1, "end": "close", "rows": [
    {"profile": "Hero\x1fS1\x1f7", "do": "plan", "plan": "Night"},
    {"profile": "Bob\x1fS1\x1f8", "do": "autopilot"},
    {"profile": "Ann\x1fS1\x1f9", "do": "gather"},
    {"profile": "Cy\x1fS1\x1f10", "do": "plan", "plan": "Day", lostmark.KEY: "plan:Day"}]}


@pytest.fixture
def chain_file(monkeypatch: pytest.MonkeyPatch) -> str:
    path = os.path.join(os.path.dirname(paths.SETTINGS), "chain.json")
    monkeypatch.setattr(chain, "CHAIN_FILE", path)
    return path


def test_a_chain_the_app_wrote_is_a_fixed_point(chain_file: str) -> None:
    put(chain_file, CHAIN_FILE_ROWS)
    rows, end = chain.load()
    chain.save(rows, end)
    first = raw(chain_file)
    chain.save(*chain.load())
    assert raw(chain_file) == first
    assert parsed(chain_file) == CHAIN_FILE_ROWS                      # the lost mark of a plan row, too


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_a_chain_edited_in_notepad_is_read_and_written_clean(chain_file: str, bom: bool, crlf: bool) -> None:
    put(chain_file, CHAIN_FILE_ROWS, bom=bom, crlf=crlf)
    chain.save(*chain.load())
    assert not raw(chain_file).startswith(BOM)
    assert parsed(chain_file) == CHAIN_FILE_ROWS


def test_a_chain_written_without_an_end_stays_on_stay(chain_file: str) -> None:
    put(chain_file, {"rows": [{"profile": "Hero", "do": "autopilot"}]})
    chain.save(*chain.load())
    assert parsed(chain_file) == {"format": 1, "end": "stay", "rows": [{"profile": "Hero", "do": "autopilot"}]}


def test_the_keys_of_a_newer_version_stay_through_the_chains_save_and_the_edit_of_its_rows(chain_file: str) -> None:
    """save() writes the keys of a Row and keeps every key it doesn't know, in the file and in each row, and every
    row it can't use; edit_rows() (what a deleted plan does) writes the file back as it stands: the same."""
    newer = {"format": 1, "end": "stay", "zz": 1, "rows": [
        {"profile": "Hero", "do": "plan", "plan": "Night", "zz_row": 2}, {"profile": "Bob", "do": "market"}]}
    put(chain_file, newer)
    assert chain.edit_rows(lambda row: row.update(note="x") is None) == 2
    assert parsed(chain_file)["zz"] == 1 and parsed(chain_file)["rows"][0]["zz_row"] == 2
    chain.save(*chain.load())
    assert parsed(chain_file) == {"format": 1, "end": "stay", "zz": 1, "rows": [
        {"profile": "Hero", "do": "plan", "plan": "Night", "zz_row": 2, "note": "x"},
        {"profile": "Bob", "do": "market", "note": "x"}]}


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_a_newer_chain_edited_in_notepad_is_written_clean_with_every_key_and_saved_twice_the_same(
        chain_file: str, bom: bool, crlf: bool) -> None:
    newer = {"format": 2, "end": "close", "zz": {"a": 1}, "rows": [
        {"profile": "Hero", "do": "plan", "plan": "Night", "zz_row": [1]}, {"do": "gather"}, {"profile": "Bob", "do": "autopilot"}]}
    put(chain_file, newer, bom=bom, crlf=crlf)
    chain.save(*chain.load())
    first = raw(chain_file)
    assert not first.startswith(BOM) and parsed(chain_file) == newer
    chain.save(*chain.load())
    assert raw(chain_file) == first


def test_an_older_chain_without_its_end_or_its_format_gains_them_and_nothing_else(chain_file: str) -> None:
    put(chain_file, {"rows": [{"profile": "Hero", "do": "gather"}]})
    chain.save(*chain.load())
    assert parsed(chain_file) == {"format": 1, "end": "stay", "rows": [{"profile": "Hero", "do": "gather"}]}


def test_the_chains_day_marks_are_a_fixed_point() -> None:
    chain.mark("Hero\x1fS1\x1f7", 120.0)
    chain.mark("Bob\x1fS1\x1f8")
    first = raw(os.path.join(paths.PROFILES, chain.DONE_FILE))
    day = parsed(os.path.join(paths.PROFILES, chain.DONE_FILE))
    assert set(day) == {"day", "done"} and set(day["done"]["Hero\x1fS1\x1f7"]) == {"spare", "redone"}
    chain.mark("Hero\x1fS1\x1f7", 120.0)                                  # a second mark: redone counts up, nothing else
    assert parsed(os.path.join(paths.PROFILES, chain.DONE_FILE))["done"]["Bob\x1fS1\x1f8"] == day["done"]["Bob\x1fS1\x1f8"]
    assert first != raw(os.path.join(paths.PROFILES, chain.DONE_FILE))


# ---------------------------------------------------------------- the transfer's settings and state
TRANSFER: dict[str, Any] = {"payer": "Hero\x1fS1\x1f7", "receiver": "Bob\x1fS1\x1f8", "gear": 8400, "target": 4,
                            "reserve": 0, "per_lap": 4, "payer_where": "city", "receiver_where": "gang:Disorder"}


def test_the_transfer_settings_are_a_fixed_point_and_lose_no_key() -> None:
    transfer.save_settings(TRANSFER)
    first = raw(transfer.settings_path())
    assert parsed(transfer.settings_path()) == TRANSFER
    transfer.save_settings(transfer.load_settings())
    assert raw(transfer.settings_path()) == first


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True)])
def test_the_transfer_settings_edited_in_notepad_read_and_are_written_clean(bom: bool, crlf: bool) -> None:
    put(transfer.settings_path(), TRANSFER, bom=bom, crlf=crlf)
    got = transfer.load_settings()
    assert got == TRANSFER
    transfer.save_settings(got)
    assert parsed(transfer.settings_path()) == TRANSFER and not raw(transfer.settings_path()).startswith(BOM)


def test_old_transfer_settings_gain_the_defaults_and_the_first_builds_file_is_still_read() -> None:
    old = os.path.join(os.path.dirname(paths.SETTINGS), transfer.OLD_SETTINGS)
    put(old, {"payer": "Hero", "receiver": "Bob", "target": 3})
    got = transfer.load_settings()
    assert got["payer"] == "Hero" and got["target"] == 3 and got["per_lap"] == transfer.DEFAULTS["per_lap"]
    transfer.save_settings(got)
    assert set(parsed(transfer.settings_path())) == set(transfer.DEFAULTS)


def test_the_keys_of_a_newer_version_stay_in_the_transfer_settings_when_they_are_saved() -> None:
    """load_settings gives the keys it knows (so the window sees nothing new), save_settings writes those and
    keeps the others of the file, after them."""
    put(transfer.settings_path(), dict(TRANSFER, zz_newer=1))
    assert transfer.load_settings() == TRANSFER
    transfer.save_settings(transfer.load_settings())
    assert parsed(transfer.settings_path()) == dict(TRANSFER, zz_newer=1)
    assert list(parsed(transfer.settings_path())) == list(transfer.DEFAULTS) + ["zz_newer"]
    first = raw(transfer.settings_path())
    transfer.save_settings(transfer.load_settings())
    assert raw(transfer.settings_path()) == first


def test_the_keys_of_a_newer_version_stay_in_a_pairs_state_row_and_the_other_pairs_are_left_alone() -> None:
    put(transfer.state_path(), {"Hero>Bob": {"laps": 2, "zz_row": {"a": 1}}, "Ann>Cy": {"laps": 9, "zz": [1]}}, bom=True)
    transfer.save_state("Hero>Bob", transfer.load_state("Hero>Bob"))
    after = parsed(transfer.state_path())
    assert after["Hero>Bob"]["zz_row"] == {"a": 1} and after["Hero>Bob"]["laps"] == 2
    assert after["Ann>Cy"] == {"laps": 9, "zz": [1]} and not raw(transfer.state_path()).startswith(BOM)


def test_the_transfer_state_comes_back_whole_and_other_pairs_are_left_alone() -> None:
    mine = transfer.State(gear=8400, bought=[1, 2], stored=[3], taken=[4], crystals={"Red": 2}, shards={"Fire": 5},
                          spent=100, received=50, pieces=3, laps=2, over=True, resume_at=12.5, waits=1, note="hi",
                          learned={"Red": {"a": 1}}, proven=[8400], pending={"kind": "buy", "uid": 5, "before": [1]})
    other = transfer.State(laps=9)
    transfer.save_state("Hero>Bob", mine)
    transfer.save_state("Ann>Cy", other)
    first = raw(transfer.state_path())
    back = transfer.load_state("Hero>Bob")
    assert {k: v for k, v in vars(back).items() if k != "updated"} == {k: v for k, v in vars(mine).items() if k != "updated"}
    transfer.save_state("Hero>Bob", back)
    after = parsed(transfer.state_path())
    assert set(after) == {"Hero>Bob", "Ann>Cy"} and after["Ann>Cy"]["laps"] == 9
    assert first and set(after["Hero>Bob"]) == set(vars(mine))                # every field of a state is written


def test_the_keys_of_the_action_in_hand_and_the_counts_it_cant_read_stay_in_a_pairs_row() -> None:
    row = {"laps": 2, "crystals": {"Red": 2, "zz": "x"}, "shards": {"zz": {"a": 1}},
           "pending": {"kind": "take", "number": 3, "before": [1], "zz_inner": [4]}, "zz_row": 1}
    put(transfer.state_path(), {"Hero>Bob": row}, bom=True)
    for _ in range(2):
        transfer.save_state("Hero>Bob", transfer.load_state("Hero>Bob"))
    after = parsed(transfer.state_path())["Hero>Bob"]
    assert after["crystals"] == row["crystals"] and after["shards"] == row["shards"]
    assert after["pending"] == row["pending"] and after["zz_row"] == 1


def test_the_lists_of_piece_numbers_of_a_transfer_state_are_written_from_what_this_version_reads() -> None:
    """PINNED AS IT IS: the lists of piece numbers (bought, stored, taken, proven, and the numbers an action in
    hand saw before) are this version's own: an element that is not a whole number is left out when the state is
    saved, as a count that is not a whole number or a block of the wrong type is replaced by this version's."""
    put(transfer.state_path(), {"Hero>Bob": {"bought": [1, "x", 2.5, True, 3], "stored": "no", "proven": [8400, None],
                                             "pending": {"kind": "buy", "before": [1, "x"]}}})
    transfer.save_state("Hero>Bob", transfer.load_state("Hero>Bob"))
    after = parsed(transfer.state_path())["Hero>Bob"]
    assert after["bought"] == [1, 3] and after["stored"] == [] and after["proven"] == [8400]
    assert after["pending"] == {"kind": "buy", "before": [1]}


def test_a_transfer_state_row_of_another_shape_is_read_as_empty_and_not_crashed_on() -> None:
    put(transfer.state_path(), {"Hero>Bob": ["oops"], "Ann>Cy": {"laps": "many", "bought": "x", "pending": {"kind": "no"}}})
    assert vars(transfer.load_state("Hero>Bob")) == vars(transfer.State(updated=0.0)) | {"updated": 0.0}
    assert transfer.load_state("Ann>Cy").laps == 0 and transfer.load_state("Ann>Cy").pending == {}


# ---------------------------------------------------------------- shortcuts.txt
def shortcuts_file() -> str:
    return shortcuts.file_path()


def test_the_shortcuts_the_app_wrote_are_a_fixed_point_and_come_back_the_same() -> None:
    table = shortcuts.defaults()
    table["run_start"] = shortcuts.Shortcut("Ctrl+F8", shortcuts.IN_GAMES)
    table["tools_gem"] = shortcuts.Shortcut("", shortcuts.IN_APP)
    shortcuts.save(table)
    first = raw(shortcuts_file())
    back, problems = shortcuts.load()
    assert problems == [] and back == table
    shortcuts.save(back)
    assert raw(shortcuts_file()) == first
    assert b"\r\n" in first and b"\n" not in first.replace(b"\r\n", b"")      # always Windows line ends


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_shortcuts_edited_in_notepad_are_read(bom: bool, crlf: bool) -> None:
    put(shortcuts_file(), "# my keys\nrun_start = F7 = inapp\n\nrun_toggle = none = global\n", bom=bom, crlf=crlf)
    table, problems = shortcuts.load()
    assert problems == []
    assert table["run_start"] == shortcuts.Shortcut("F7", shortcuts.IN_APP)
    assert table["run_toggle"] == shortcuts.Shortcut("", shortcuts.EVERYWHERE)
    assert table["run_stop"] == shortcuts.defaults()["run_stop"]


def test_a_shortcut_line_that_cant_be_used_is_said_and_stays_in_the_file_when_it_is_saved() -> None:
    """Such a line (an action a newer version has, a key the bot doesn't take) is reported and that action keeps its
    default; saving the table keeps the line (and the player's comments and blank lines) where they are, so a line a
    newer version wrote is never lost, and it is said again at the next load, as before."""
    text = "# mine\n\nrun_start = F7 = inapp\nqueue_next = F9 = games\nrun_stop = Q = inapp\n"
    put(shortcuts_file(), text)
    table, problems = shortcuts.load()
    assert len(problems) == 2
    assert table["run_start"].keys == "F7" and table["run_stop"] == shortcuts.defaults()["run_stop"]
    shortcuts.save(table)
    assert raw(shortcuts_file()).decode().replace("\r\n", "\n").startswith(text)
    assert shortcuts.load() == (table, problems)
    first = raw(shortcuts_file())
    shortcuts.save(table)
    assert raw(shortcuts_file()) == first


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_shortcuts_with_lines_of_a_newer_version_edited_in_notepad_are_written_clean_and_saved_twice_the_same(
        bom: bool, crlf: bool) -> None:
    put(shortcuts_file(), "# mine\nrun_start = F7 = inapp\nqueue_next = F9 = games\n", bom=bom, crlf=crlf)
    table, problems = shortcuts.load()
    shortcuts.save(table)
    first = raw(shortcuts_file())
    assert not first.startswith(BOM) and first.startswith(b"# mine\r\nrun_start = F7 = inapp\r\nqueue_next = F9 = games\r\n")
    shortcuts.save(shortcuts.load()[0])
    assert raw(shortcuts_file()) == first and shortcuts.load() == (table, problems)


def test_a_shortcuts_file_of_an_older_version_without_some_actions_gains_their_lines_and_loses_nothing() -> None:
    put(shortcuts_file(), "run_start = F7 = inapp\n")
    table, problems = shortcuts.load()
    assert problems == []
    shortcuts.save(table)
    assert shortcuts.load() == (table, [])
    assert {a.id for a in shortcuts.ACTIONS} <= {line.split(" = ")[0] for line in raw(shortcuts_file()).decode().splitlines()}


def test_no_shortcuts_file_means_every_default_and_nothing_is_written() -> None:
    assert shortcuts.load() == (shortcuts.defaults(), [])
    assert not os.path.exists(shortcuts_file())


# ---------------------------------------------------------------- results
RECORD: dict[str, Any] = {"start": "2026-12-20 22:30:00", "kind": "farming", "character": "Hero", "kills": 120,
                          "zz_newer": {"a": 1}}


def test_reading_the_results_never_changes_the_file_and_keeps_what_a_record_holds() -> None:
    path = stats.file_of("Hero")
    line = json.dumps(RECORD)
    older = {"start": "2026-12-19 22:30:00", "kills": 5}
    text = "\r\n".join([json.dumps(older), "not json", line, line, "[1]", ""])
    data = put(path, text, bom=True, indent=None)
    got = stats.runs("Hero", kind=None)
    assert raw(path) == data                                   # read only: not a byte changed
    assert [r.get("kills") for r in got] == [5, 120]            # the bad lines cost only themselves, a repeat counts once
    assert got[1]["zz_newer"] == {"a": 1}


def test_a_run_in_progress_checkpoint_is_recovered_without_losing_the_record(monkeypatch: pytest.MonkeyPatch,
                                                                              tmp_path: Any) -> None:
    results = str(tmp_path / "results")
    monkeypatch.setattr(stats, "RESULTS", results)
    os.makedirs(results)
    put(os.path.join(results, "Hero.2026-12-20_22-30-00.running"),
        {"who": "Hero", "records": [dict(RECORD, kills=7, minutes=30)]}, indent=None)
    assert stats.recover() == 1
    with open(os.path.join(results, "Hero.jsonl"), encoding="utf-8-sig") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    assert [r["kills"] for r in lines] == [7] and lines[0]["zz_newer"] == {"a": 1}
    assert not [n for n in os.listdir(results) if n.endswith(".running")]


# ---------------------------------------------------------------- the runs to carry on
ROW: dict[str, Any] = {"item": "plan:Night", "text": "farm map=5121", "fingerprint": "ab", "path": [{"i": 3}],
                       "day": "", "zz_row_extra": 1,
                       resume.ON_STOP: {"why": "stopped", "farmed": True, "upto": 4, "path": [{"i": 1, "turn": 2}],
                                        "message": "enough", "final": True, "chain_end": "close"},
                       "bag_start": {"#101": 3, "n:wolf fur": 2}}


def test_a_run_to_carry_on_keeps_every_key_and_leaves_other_characters_rows_alone() -> None:
    other: dict[str, Any] = {"item": "script:Chores", "text": "x", "path": [], "day": "2026-01-01", "zz": 1}
    resume.save("Ann", other)
    resume.save("Hero\x1fS1\x1f7", ROW)
    got = resume.get("Hero\x1fS1\x1f7")
    assert got is not None and differences({k: v for k, v in ROW.items() if k != "day"}, got) == []
    assert got[resume.ON_STOP] == ROW[resume.ON_STOP] and got["bag_start"] == ROW["bag_start"]
    assert resume.get("Ann") == other
    resume.save("Hero\x1fS1\x1f7", got)                                  # saved again as it was read
    assert resume.get("Hero\x1fS1\x1f7") == got
    assert resume.on_stop_cause(got) is not None and resume.bag_from_row(got["bag_start"]) == {101: 3, "wolf fur": 2}


def test_a_run_to_carry_on_written_by_an_older_version_is_read_with_no_on_stop_and_no_bag() -> None:
    old: dict[str, Any] = {"item": "plan:Night", "text": "farm", "path": [], "day": ""}
    resume.save("Hero", old)
    got = resume.get("Hero")
    assert got is not None and resume.on_stop_cause(got) is None and resume.bag_from_row(got.get("bag_start")) is None


def test_the_interrupted_runs_file_edited_in_notepad_is_read(tmp_path: Any) -> None:
    path = os.path.join(paths.PROFILES, resume.FILE)
    put(path, {"Hero": dict(ROW, day="2026-12-20")}, bom=True, crlf=True)
    assert resume.get("Hero") is not None
    resume.save("Bob", {"item": "plan:Day", "text": "x", "path": []})
    after = parsed(path)
    assert set(after) == {"Hero", "Bob"} and after["Hero"]["zz_row_extra"] == 1
    assert not raw(path).startswith(BOM)


def test_the_games_restarts_of_other_characters_and_days_are_not_kept_beyond_today() -> None:
    day = "2026-12-20"
    path = os.path.join(paths.PROFILES, resume.RESTARTS)
    put(path, {"Ann": {"day": "2026-12-01", "count": 2}, "Bob": {"day": day, "count": 1}})
    assert resume.note_restart("Hero", day) == 1
    assert parsed(path) == {"Bob": {"day": day, "count": 1}, "Hero": {"day": day, "count": 1}}


def test_a_row_that_is_not_an_object_is_dropped_when_the_file_is_saved() -> None:
    """PINNED AS IT IS: rows() and the saves keep objects only (a row of another shape is no run to carry on)."""
    put(os.path.join(paths.PROFILES, resume.FILE), {"Ann": "oops", "Bob": dict(ROW)})
    resume.save("Hero", ROW)
    assert set(parsed(os.path.join(paths.PROFILES, resume.FILE))) == {"Bob", "Hero"}


# ---------------------------------------------------------------- the file's bytes read back, once more, as a whole
def test_the_semantic_comparison_itself_sees_a_lost_nested_key() -> None:
    """The yardstick of this file: a key gone from the depths, a changed value and a changed list are all seen."""
    assert differences({"a": {"b": 1, "c": [1, 2]}}, {"a": {"b": 1, "c": [1, 2]}, "d": 0}) == []
    assert differences({"a": {"b": 1}}, {"a": {}}) == ["a.b: gone"]
    assert differences({"a": {"c": [1, 2]}}, {"a": {"c": [1]}}) == ["a.c: [1, 2] became [1]"]
    assert differences({"a": 1}, {"a": 2}) == ["a: 1 became 2"]
    assert copy.deepcopy(OLD_PROFILE) == OLD_PROFILE
