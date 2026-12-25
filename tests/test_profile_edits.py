"""What a player typed or chose stays: keys set by hand survive a scan, an import takes only a real
character file and leaves the destination's own schedule alone, the Autopilot window writes only its
own choices, Advanced and Scan now keep what the character window shows but has not saved, and a
profile file written by hand (a byte order mark, an empty value) still reads."""
from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest

from conftest import returning
from unclefarmer import scan, schedule, settings
from unclefarmer.engine import autopilot, plan as plans, resume
from unclefarmer.gui.autopilot import sync_schedule
from unclefarmer.gui.mainparts.base import saved_item
from unclefarmer.gui.profile import KEYS

wx = pytest.importorskip("wx")

HERO = "Hero"
BOB = "Bob"


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    window = wx.Frame(None)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


def _advanced(frame: Any, p: dict[str, Any]) -> Any:
    from unclefarmer.gui import profile as gui
    d = gui.AdvancedDialog(frame, HERO, p)
    d.EndModal = returning(None)                                      # type: ignore[method-assign]
    return d


# ---------------------------------------------------------------- keys typed by hand
GAME = {"keys": {"sheet_key": "c", "pk_key": "x", "move_keys": {"up": "w", "down": "s", "left": "a", "right": "d"}},
        "skill_keys": [{"slot": 1, "page": 1, "key": "y", "skill": "A"}, {"slot": 2, "page": 1, "key": "u", "skill": "B"}]}


def test_a_scan_keeps_the_keys_typed_by_hand_and_fills_the_others(frame: Any) -> None:
    p = settings.load_profile(HERO)
    d = _advanced(frame, p)
    try:
        i = [k for k, _label in KEYS].index("sheet_key")
        d.keys["sheet_key"] = "f9"
        d.key_list.SetItem(i, 1, "f9")
        d.attack_keys.SetValue("z")
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    settings.save_profile(HERO, p)
    again = settings.load_profile(HERO)                                  # what the next scan finds in the file
    scan.apply(again, GAME)
    assert again["sheet_key"] == "f9" and again["attack_keys"] == ["z"]  # typed: kept
    assert again["pk_key"] == "x"                                         # not typed: the game's
    assert again["scan"] == GAME


def _type_key(frame: Any, p: dict[str, Any], setting: str, value: str) -> None:
    """The Advanced window opened on p, one key typed in it, and OK."""
    d = _advanced(frame, p)
    try:
        d.keys[setting] = value
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()


def test_reading_the_keys_from_the_game_gives_them_back_to_the_scan(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import profile as gui
    monkeypatch.setattr(gui, "info", returning(None))
    monkeypatch.setattr(gui.gamekeys, "read", returning({"W_SELF_INFO": "c"}))
    p = settings.load_profile(HERO)
    _type_key(frame, p, "sheet_key", "f9")
    d = _advanced(frame, p)
    try:
        d.on_read(wx.CommandEvent())
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    assert p["sheet_key"] == "c"
    scan.apply(p, dict(GAME, keys={"sheet_key": "v"}))
    assert p["sheet_key"] == "v"


def test_a_key_typed_back_to_what_the_game_has_follows_the_game_again(frame: Any) -> None:
    p = settings.load_profile(HERO)
    p["scan"] = GAME
    _type_key(frame, p, "sheet_key", "f9")
    scan.apply(p, dict(GAME, keys={"sheet_key": "c"}))
    assert p["sheet_key"] == "f9"
    p["scan"] = GAME
    _type_key(frame, p, "sheet_key", "c")                       # the game's own key, from the last scan
    scan.apply(p, dict(GAME, keys={"sheet_key": "v"}))
    assert p["sheet_key"] == "v"
    d = _advanced(frame, p)
    try:
        d.attack_keys.SetValue("z")
        d.on_ok(wx.CommandEvent())
        assert p["attack_keys"] == ["z"]
        d.attack_keys.SetValue("y u")                              # the keys of the page-one skills
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    scan.apply(p, dict(GAME, skill_keys=[{"slot": 1, "page": 1, "key": "i", "skill": "A"}]))
    assert p["attack_keys"] == ["i"]


def test_opening_advanced_and_pressing_ok_changes_nothing_the_scan_fills(frame: Any) -> None:
    p = settings.load_profile(HERO)
    d = _advanced(frame, p)
    try:
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    scan.apply(p, GAME)
    assert p["pk_key"] == "x" and p["sheet_key"] == "c" and p["attack_keys"] == ["y", "u"]


def test_an_unreadable_mark_list_is_ignored() -> None:
    p: dict[str, Any] = {"keys_by_hand": "sheet_key", "sheet_key": "f9"}
    scan.apply(p, GAME)
    assert p["sheet_key"] == "c"


# ---------------------------------------------------------------- importing a character
def test_a_file_with_no_known_choice_cannot_be_imported(tmp_path: Path) -> None:
    for name, raw, message in (
            ("settings.json", {"language": "en", "game_speech": "always", "speak": True}, "application's settings file"),
            ("app.json", {"language": "en", "speak": True}, "application's settings file"),
            ("plan.json", {"drop_keep_minutes": 5, "level_keep_xp": 100}, "doesn't contain any character settings"),
            ("empty.json", {}, "doesn't contain any character settings"),
            ("other.json", {"x": 1}, "doesn't contain any character settings")):
        path = tmp_path / name
        path.write_text(json.dumps(raw), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            settings.read_profile_export(str(path))


def test_a_file_with_a_few_choices_imports_and_says_the_rest_goes_back_to_defaults(tmp_path: Path) -> None:
    path = tmp_path / "friend.json"
    path.write_text(json.dumps({"hp_potion": "Small", "attack_gap": 0.8}), encoding="utf-8")
    name, got, left_out = settings.read_profile_import(str(path))
    assert name == "friend" and got["attack_gap"] == 0.8 and left_out
    assert got["bag_rules"] == settings.PROFILE_DEFAULTS["bag_rules"]      # what the file left out: the default
    assert settings.read_profile_export(str(path))[1] == got
    whole = tmp_path / "whole.json"
    whole.write_text(json.dumps(dict(settings.PROFILE_DEFAULTS)), encoding="utf-8")
    assert settings.read_profile_import(str(whole))[2] is False
    envelope = tmp_path / "e.unclefarmer-profile.json"
    envelope.write_text(json.dumps({"format": settings.PROFILE_EXPORT_FORMAT, "version": 1, "character": "Src",
                                    "settings": {}}), encoding="utf-8")
    assert settings.read_profile_import(str(envelope))[2] is True


def test_a_few_choices_replace_the_rest_with_defaults_but_keep_the_destinations_own_facts(tmp_path: Path) -> None:
    settings.save_profile(BOB, dict(settings.PROFILE_DEFAULTS, attack_gap=0.3, autopilot_schedule="bobs",
                                    scan={"class": "Priest"}))
    path = tmp_path / "few.json"
    path.write_text(json.dumps({"hp_potion": "Small"}), encoding="utf-8")
    _name, got, _left = settings.read_profile_import(str(path))
    settings.import_profile(BOB, got)
    saved = settings.load_profile(BOB)
    assert saved["attack_gap"] == settings.PROFILE_DEFAULTS["attack_gap"] and saved["hp_potion"] == "Small"
    assert saved["autopilot_schedule"] == "bobs" and saved["scan"] == {"class": "Priest"}


def test_a_profile_file_and_a_trimmed_one_with_an_identity_still_import(tmp_path: Path) -> None:
    whole = tmp_path / "whole.json"
    whole.write_text(json.dumps(dict(settings.PROFILE_DEFAULTS, attack_gap=0.9)), encoding="utf-8")
    assert settings.read_profile_export(str(whole))[1]["attack_gap"] == 0.9
    trimmed = tmp_path / "trimmed.json"
    trimmed.write_text(json.dumps({"pk_mode": 2, "attack_gap": 0.8}), encoding="utf-8")
    assert settings.read_profile_export(str(trimmed))[1]["attack_gap"] == 0.8


def test_an_import_leaves_the_destinations_schedule_and_identity_alone(tmp_path: Path) -> None:
    source = settings.character_profile("Src", 5, "S1")
    settings.save_profile(source, dict(settings.PROFILE_DEFAULTS, autopilot_schedule="abc123", attack_gap=0.7))
    export = tmp_path / "src.unclefarmer-profile.json"
    settings.export_profile(source, str(export))
    name, imported = settings.read_profile_export(str(export))
    assert name == source and "autopilot_schedule" not in imported
    assert "_unclefarmer_character_identity" not in imported
    settings.save_profile(BOB, dict(settings.PROFILE_DEFAULTS, autopilot_schedule="bobs"))
    settings.import_profile(BOB, imported)
    got = settings.load_profile(BOB)
    assert got["attack_gap"] == 0.7 and got["autopilot_schedule"] == "bobs"
    settings.import_profile("Eve", dict(imported, autopilot_schedule="abc123"))
    assert settings.load_profile("Eve")["autopilot_schedule"] == ""      # nothing of its own: nothing carried over


def test_an_old_export_that_carries_a_schedule_is_cleaned_when_read(tmp_path: Path) -> None:
    path = tmp_path / "old.unclefarmer-profile.json"
    path.write_text(json.dumps({"format": settings.PROFILE_EXPORT_FORMAT, "version": 1, "character": "Src",
                                "settings": {"autopilot_schedule": "abc123", "attack_gap": 0.6,
                                             "_unclefarmer_character_identity": "Src\x1fS1\x1f5"}}), encoding="utf-8")
    _name, imported = settings.read_profile_export(str(path))
    assert "autopilot_schedule" not in imported and "_unclefarmer_character_identity" not in imported


def test_an_imported_schedule_id_cannot_take_over_the_sources_schedule(tmp_path: Path) -> None:
    sched = schedule.Scheduler(str(tmp_path / "schedules.json"))
    now = dt.datetime(2026, 12, 1, 10, 0)
    sid = sync_schedule(sched, {"autopilot_start": "daily", "autopilot_time": "06:30"}, "Src", ("plan", "margit"), now)
    contaminated = {"autopilot_start": "manual", "autopilot_schedule": sid}       # a profile an old import made
    assert sync_schedule(sched, contaminated, BOB, None, now) == ""
    kept = sched.get(sid)
    assert kept is not None and kept["character"] == "Src"                         # still the source's
    mine = sync_schedule(sched, {"autopilot_start": "daily", "autopilot_time": "07:00", "autopilot_schedule": sid},
                         BOB, ("plan", "margit"), now)
    assert mine and mine != sid and sched.get(mine) is not None
    again = sched.get(sid)
    assert again is not None and (again["character"], again["time"]) == ("Src", "06:30")


def test_the_schedule_of_the_same_character_in_any_spelling_is_still_its_own(tmp_path: Path) -> None:
    sched = schedule.Scheduler(str(tmp_path / "schedules.json"))
    now = dt.datetime(2026, 12, 1, 10, 0)
    key = settings.character_profile(HERO, 7, "S1")
    old = sched.add({"item": "plan:margit", "character": HERO, "repeat": schedule.DAILY, "time": "06:00", "date": "",
                     "days": [], "enabled": True}, now)
    p = {"autopilot_start": "daily", "autopilot_time": "08:00", "autopilot_schedule": str(old["id"])}
    assert sync_schedule(sched, p, key, ("plan", "margit"), now) == str(old["id"])
    assert len(sched.items) == 1 and sched.items[0]["time"] == "08:00"


# ---------------------------------------------------------------- the Autopilot window
def test_the_autopilot_window_writes_only_its_own_choices(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.autopilot import AutopilotDialog
    settings.save_profile(HERO, dict(settings.PROFILE_DEFAULTS, hearth_home="Old town"))
    d = AutopilotDialog(frame, HERO, [("plan", "margit")], None)
    try:
        monkeypatch.setattr(d, "EndModal", returning(None))
        learned = settings.load_profile(HERO)                  # a scan or a run saves while the window is open
        learned["hearth_home"] = "New town"
        learned["scan"] = {"class": "Hunter"}
        settings.save_profile(HERO, learned)
        d.start.SetSelection(1)
        d.done(wx.ID_OK)
        d.p["autopilot_schedule"] = "s1"                        # the main window's second write
        settings.save_profile(HERO, d.p)
    finally:
        d.Destroy()
    saved = settings.load_profile(HERO)
    assert saved["hearth_home"] == "New town" and saved["scan"] == {"class": "Hunter"}
    assert saved["autopilot_start"] == "daily" and saved["autopilot_schedule"] == "s1"


# ---------------------------------------------------------------- Advanced and Scan now
def _hero_with_scan() -> dict[str, Any]:
    s: dict[str, Any] = {"beasts": [{"name": "Wind", "kind": "swift", "speed": 3, "level": 1},
                                    {"name": "Fang", "kind": "fierce", "speed": 0, "level": 2}],
                         "hotkeys": [{"slot": 1, "key": "1", "item": "Red Potion", "count": 5, "type": 1}],
                         "bag": [{"name": "Red Potion", "count": 5}, {"name": "Big Red Potion", "count": 2},
                                 {"name": "Blue Potion", "count": 1}], "pets": []}
    settings.save_profile(HERO, dict(settings.PROFILE_DEFAULTS, scan=s))
    return s


def test_advanced_keeps_the_pet_settings_typed_on_the_character_window(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import profile as gui
    monkeypatch.setattr(gui.AdvancedDialog, "EndModal", returning(None))
    def show_modal(self: Any) -> int:
        self.on_ok(wx.CommandEvent())
        return wx.ID_OK
    monkeypatch.setattr(gui.AdvancedDialog, "ShowModal", show_modal)
    settings.save_profile(HERO, dict(settings.PROFILE_DEFAULTS))
    d = gui.ProfileDialog(frame, HERO)
    try:
        d.pet_care["pet_heal_below"].SetValue(40)
        d.pet_care["food_below"].SetValue(30)
        d.on_advanced(wx.CommandEvent())
        assert d.pet_care["pet_heal_below"].GetValue() == 40 and d.pet_care["food_below"].GetValue() == 30
        assert d.p["pet_heal_below"] == 40 and d.p["pet_food_below"] == 30
    finally:
        d.Destroy()


def test_scan_now_keeps_the_mount_beast_and_potion_choices_not_saved_yet(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import profile as gui

    class Link:
        def __init__(self, **_kw: Any) -> None: ...

        def __enter__(self) -> "Link":
            return self

        def __exit__(self, *_a: Any) -> None: ...
    s = _hero_with_scan()
    monkeypatch.setattr(gui, "games", returning([(1, HERO, "")]))
    monkeypatch.setattr(gui, "AgentLink", Link)
    monkeypatch.setattr(gui, "info", returning(None))
    monkeypatch.setattr(gui.scan, "scan", returning(dict(s, when="later")))
    d = gui.ProfileDialog(frame, HERO)
    try:
        d.speed_beast.SetSelection(d.speed_values.index("Wind"))
        d.fight_beast.SetSelection(d.fight_values.index("Fang"))
        d.potion_ui["hp"]["choice"].SetSelection(d.potion_ui["hp"]["values"].index("Big Red Potion"))
        d.on_scan(wx.CommandEvent())
        assert d.speed_values[d.speed_beast.GetSelection()] == "Wind"
        assert d.fight_values[d.fight_beast.GetSelection()] == "Fang"
        hp = d.potion_ui["hp"]
        assert hp["values"][hp["choice"].GetSelection()] == "Big Red Potion"
    finally:
        d.Destroy()


def test_scan_now_still_clears_a_beast_that_is_gone(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import profile as gui

    class Link:
        def __init__(self, **_kw: Any) -> None: ...

        def __enter__(self) -> "Link":
            return self

        def __exit__(self, *_a: Any) -> None: ...
    s = _hero_with_scan()
    monkeypatch.setattr(gui, "games", returning([(1, HERO, "")]))
    monkeypatch.setattr(gui, "AgentLink", Link)
    monkeypatch.setattr(gui, "info", returning(None))
    monkeypatch.setattr(gui.scan, "scan", returning(dict(s, beasts=[])))
    d = gui.ProfileDialog(frame, HERO)
    try:
        d.speed_beast.SetSelection(d.speed_values.index("Wind"))
        d.on_scan(wx.CommandEvent())
        assert d.speed_values[d.speed_beast.GetSelection()] == "auto"          # it is not there to use any more
    finally:
        d.Destroy()


# ---------------------------------------------------------------- profile files
def test_an_old_name_only_profile_is_not_duplicated_by_an_import(tmp_path: Path) -> None:
    source = settings.character_profile("Src", 5, "S1")
    settings.save_profile(source, dict(settings.PROFILE_DEFAULTS, attack_gap=0.7))
    export = tmp_path / "src.unclefarmer-profile.json"
    settings.export_profile(source, str(export))
    settings.save_profile("Old", dict(settings.PROFILE_DEFAULTS))                # a profile of the very first versions
    settings.import_profile("Old", settings.read_profile_export(str(export))[1])
    assert settings.profiles() == ["Old", source]
    assert settings.load_profile("Old")["attack_gap"] == 0.7


def test_a_profile_saved_with_a_byte_order_mark_is_listed_under_its_identity() -> None:
    key = settings.character_profile(HERO, 7, "S1")
    settings.save_profile(key, dict(settings.PROFILE_DEFAULTS))
    path = settings.profile_path(key)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    with open(path, "w", encoding="utf-8-sig") as f:                             # what Notepad does on a save
        f.write(text)
    assert settings.profiles() == [key]
    assert settings.load_profile(key)["attack_gap"] == settings.PROFILE_DEFAULTS["attack_gap"]


def test_an_empty_value_written_by_hand_gets_the_default_and_the_windows_open(frame: Any) -> None:
    from unclefarmer.gui import profile as gui
    path = settings.profile_path(HERO)
    data = dict(settings.PROFILE_DEFAULTS, sheet_quiet=True, no_damage_quick=True, bag_really_full=True,
                no_damage_timeout=None, sheet_every=None, bag_full_at=None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    p = settings.load_profile(HERO)
    assert (p["no_damage_timeout"], p["sheet_every"], p["bag_full_at"]) == (
        settings.PROFILE_DEFAULTS["no_damage_timeout"], settings.PROFILE_DEFAULTS["sheet_every"],
        settings.PROFILE_DEFAULTS["bag_full_at"])
    d = gui.AdvancedDialog(frame, HERO, p)
    d.Destroy()


# ---------------------------------------------------------------- scripts of the day
def test_the_script_of_the_day_is_found_whatever_the_displayed_name_has() -> None:
    for display in ("Hero", "Hero – S1", "Hero.Bob (S1)"):
        day = autopilot.item_for({"autopilot_how": "script", "autopilot_plan": "plan:margit"}, display, "farm\n")
        assert day is not None and day[1] in plans.script_names(), display
        best = autopilot.item_for({"autopilot_farm": "best"}, display, None)
        assert best is not None and best[1] in plans.script_names(), display
        written = autopilot.write_day({"autopilot_how": "script"}, display, "farm\n")
        assert written in plans.script_names(), display


def test_a_reference_saved_before_the_name_was_cleaned_still_finds_its_script() -> None:
    display = "Hero – S1"
    day = autopilot.item_for({"autopilot_how": "script"}, display, "farm\n")
    assert day is not None
    old = autopilot.DAY_SCRIPT % display                            # the name older versions saved: with the dash
    assert old != day[1]
    assert saved_item("script:" + old) == day
    assert schedule.item_of(cast("schedule.Schedule", {"item": "script:" + old})) == day
    assert resume.item_of({"item": "script:" + old}) == day
    assert saved_item("plan:margit") == ("plan", "margit")
