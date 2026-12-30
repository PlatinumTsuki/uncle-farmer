"""The freeze of what the windows do to the files they edit: each window opened on a file that
holds the player's real choices (not the defaults: values changed, an entry a newer version wrote), its OK or Save
pressed without changing anything, and the file read again. It must be what it was: not a value changed, not a
key gone, not a key gained but what is said here.

No window is shown: the dialogs are built (they need wx and a desktop, and are skipped where there is none), and the
button the player would press is pressed. A question or a message the window would put up is recorded and
asserted to be none; a window that opens another is stopped there.

What a window is allowed to add when OK is pressed is written next to its test. The files themselves, read and written
without a window, are in test_freeze_files.py and test_freeze_learned.py."""

from __future__ import annotations

import copy
import datetime as dt
import os
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from freeze_support import differences, key_order, parsed, put, raw
from unclefarmer import lostmark, paths, schedule, settings, shortcuts

wx = pytest.importorskip("wx")

SAID: list[str] = []


@pytest.fixture
def frame(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """A top window to build dialogs on; every message box and every dialog a window would open is recorded
    (SAID) and answered with no, so a test never waits for a click."""
    SAID.clear()

    def message_box(message: object, *_a: object, **_k: object) -> int:
        SAID.append(str(message))
        return int(wx.OK)

    def show_modal(self: Any) -> int:
        SAID.append("opened " + type(self).__name__)
        return int(wx.ID_CANCEL)
    monkeypatch.setattr(wx, "MessageBox", message_box)
    monkeypatch.setattr(wx.Dialog, "ShowModal", show_modal)
    app = wx.App.Get() or wx.App(False)
    try:
        top = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield top
    top.Destroy()
    del app


def nothing(*_a: Any, **_k: Any) -> None:
    return None


def no_modal_loop(_window: Any) -> None:
    """EndModal of a dialog that was never shown: it has no modal loop to end."""
    _window.EndModal = nothing


def save(d: Any) -> None:
    """Press the window's OK or Save: its own closing method where it has one (done, finish), else its OK button."""
    no_modal_loop(d)
    if d.FindWindowById(wx.ID_OK) is not None:
        evt = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
        evt.SetEventObject(d.FindWindowById(wx.ID_OK))
        d.FindWindowById(wx.ID_OK).GetEventHandler().ProcessEvent(evt)
        return
    for name in ("finish", "done"):
        handler = getattr(d, name, None)
        if callable(handler):
            handler(wx.ID_OK)
            return
    raise AssertionError("no way to press OK on %s" % type(d).__name__)


def profile_path(character: str = "Hero") -> str:
    return settings.profile_path(character)


def stable(character: str, data: dict[str, Any]) -> dict[str, Any]:
    """The profile as the app keeps it after a few saves: the player's values over the defaults, the order settled."""
    put(profile_path(character), data)
    for _ in range(3):
        settings.save_profile(character, settings.load_profile(character))
    return parsed(profile_path(character))


# ---------------------------------------------------------------- what the windows keep in a profile
Builder = Callable[[Any], Any]


def builders() -> dict[str, tuple[str, Builder, dict[str, Any]]]:
    """name: (the profile key it writes, how to build it, the values the player has changed in it)."""
    from unclefarmer.gui import buycollection, chores, craftgear, crafting, dungeon, gathering, potions, xploss
    return {
        "chores": ("chores", lambda top: chores.ChoresDialog(top, "Hero"),
                   {"bank": False, "rebirths": 1, "chest_count": 1, "trip_lead": 15, "share_with": "Bob",
                    "share_anyone": False, "practice_minutes": 20, "before_farming": True, "feed": True,
                    "build_cannon": False, "fire_limit": 60, "zz_newer_chore": {"a": [1]}}),
        "bounties": ("chores", lambda top: chores.BountiesDialog(top, "Hero"),
                     {"bank": False, "rebirths": 1, "zz_newer_chore": 1}),
        "gathering": ("gathering", lambda top: gathering.GatheringDialog(top, "Hero", nothing),
                      {"gang": False, "gangs": ["Disorder"], "outside": False, "minutes": 30, "stop_vitality": 10,
                       "sell": False, "store": True, "free_load": 500, "zz_newer_gathering": [1]}),
        "dungeons": ("dungeon", lambda top: dungeon.DungeonDialog(top, "Hero", nothing),
                     {"pack": 2, "move_shots": True, "zz_newer_dungeon": 1}),
        "xp loser": ("xp_loser", lambda top: xploss.XpLoserDialog(top, "Hero", nothing),
                     {"mode": "lose", "lose": 5000, "max_deaths": 10, "stop_small": True, "min_loss": 300,
                      "zz_newer_xp": 1}),
        "gem maker": ("gem_maker", lambda top: crafting.GemMakerDialog(top, "Hero"),
                      {"colour": "Ruby", "level": 3, "count": 20, "max_price": 100, "keep": 5, "zz_newer_gem": 1}),
        "gem breaker": ("gem_breaker", lambda top: crafting.GemBreakerDialog(top, "Hero"),
                        {"colours": ["Ruby"], "top": 3, "keep": 2, "sell": True, "zz_newer_breaker": 1}),
        "enhancer": ("enhancer", lambda top: crafting.EnhancerDialog(top, "Hero"),
                     {"up_to": 12, "max_fails": 3, "boost": True, "zz_newer_enhancer": 1}),
        "craft equipment": ("craft_equipment", lambda top: craftgear.CraftGearDialog(top, "Hero"),
                            {"buy": True, "gold_cap": 5000, "zz_newer_craft": 1}),
        "potion maker": ("potion_maker", lambda top: potions.PotionMakerDialog(top, "Hero"),
                         {"targets": {"Large Red Potion": 50}, "gold_cap": 1000, "store": True, "zz_newer_potion": 1}),
        "buy collection": ("buy_collection", lambda top: buycollection.BuyCollectionDialog(top, "Hero"),
                           {"max_price": 150, "daily": 300, "sell_after": True, "zz_newer_buy": 1}),
    }


def default_block(top: Any, key: str, build: Builder, needs: dict[str, Any]) -> dict[str, Any]:
    """What a window writes into the profile when the player has changed nothing in it (its own defaults), found
    by pressing its Save once on a new profile. needs: what the window insists on having chosen (it refuses to
    save a gem breaker with no gem ticked), given to it as the player's own."""
    stable("Hero", {"attack_keys": ["j"], "pk_mode": 2, **({key: needs} if needs else {})})
    d = build(top)
    try:
        save(d)
    finally:
        d.Destroy()
    return dict(parsed(profile_path("Hero")).get(key) or {})


NAMES = list(builders())
# a window that has nothing to save until the player picks something is given what it needs to pick
NEEDS = {"gem breaker": {"colours": ["Ruby"]}, "potion maker": {"targets": {"Large Red Potion": 50}}}


@pytest.mark.parametrize("name", NAMES)
def test_a_tool_window_saves_the_player_s_choices_exactly_as_they_were(frame: Any, name: str) -> None:
    key, build, changed = builders()[name]
    block = default_block(frame, key, build, NEEDS.get(name, {}))
    assert block, "the window saved nothing: %s" % SAID
    mine = {"attack_keys": ["j", "y"], "pk_mode": 2, "gem_keep_arnebia": 12345, "zz_newer_setting": {"b": [2]},
            key: {**block, **changed}}
    before = stable("Hero", mine)
    SAID.clear()
    d = build(frame)
    try:
        save(d)
    finally:
        d.Destroy()
    after = parsed(profile_path())
    assert SAID == [], "the window said something: %s" % SAID
    assert differences(before, after) == [], "something the player chose was lost or changed"
    assert gained_keys(before, after) == set(), "the window added a key to the profile: %s" % gained_keys(before, after)
    assert after[key] == before[key]
    assert key_order(after) == key_order(before)


def gained_keys(before: dict[str, Any], after: dict[str, Any]) -> set[str]:
    return set(after) - set(before)


@pytest.mark.parametrize("use, share, train", [("off", False, False), ("share", True, False),
                                              ("train", False, True), ("both", True, True)])
def test_the_secret_room_shows_what_its_use_needs(frame: Any, use: str, share: bool, train: bool) -> None:
    from unclefarmer.engine import chores as engine
    from unclefarmer.gui import chores
    stable("Hero", {"attack_keys": ["j"], "pk_mode": 2,
                    "chores": {"secret_room": False, "share_trips": True, "practice_minutes": 30}})
    d = chores.ChoresDialog(frame, "Hero")
    try:
        d.use.SetSelection(engine.ROOM_USES.index(use))
        d.use.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.wxEVT_CHOICE, d.use.GetId()))
        for ctrl in (d.share_with, d.share_anyone, d.trips, d.lead):
            assert ctrl.IsThisEnabled() is share
        assert d.minutes.IsThisEnabled() is train
        assert d.room.IsThisEnabled() and d.assistant.IsThisEnabled()     # practising for want of potions uses them
        save(d)
    finally:
        d.Destroy()
    kept = parsed(profile_path())["chores"]                   # a greyed choice is kept, not lost
    assert kept["room_use"] == use and kept["secret_room"] is share
    assert kept["share_trips"] is True and kept["trip_lead"] == 10
    # sharing only: no minutes for an older version to practise, kept for when practising is chosen again
    assert (kept["practice_minutes"], kept["practice_kept"]) == ((0, 30) if use == "share" else (30, 0))
    d = chores.ChoresDialog(frame, "Hero")
    try:
        assert d.minutes.GetValue() == 30
    finally:
        d.Destroy()


def test_practising_with_no_minutes_is_not_saved(frame: Any) -> None:
    from unclefarmer.engine import chores as engine
    from unclefarmer.gui import chores
    stable("Hero", {"attack_keys": ["j"], "pk_mode": 2})
    SAID.clear()
    d = chores.ChoresDialog(frame, "Hero")
    try:
        d.use.SetSelection(engine.ROOM_USES.index("train"))
        save(d)
    finally:
        d.Destroy()
    assert any("how many minutes" in str(line) for line in SAID)
    assert "chores" not in parsed(profile_path())


def test_the_button_these_tests_press_really_saves(frame: Any) -> None:
    """The control of the other tests: a value changed in a window before the same button is pressed is in the
    file afterwards (so "nothing changed" above is not a window that never wrote)."""
    from unclefarmer.gui import chores, xploss
    stable("Hero", {"attack_keys": ["j"], "pk_mode": 2})
    d = chores.ChoresDialog(frame, "Hero")
    try:
        d.rebirth.SetSelection(1)
        d.chests.SetSelection(1)
        d.pet.SetValue("Pixie mimi")
        save(d)
    finally:
        d.Destroy()
    assert parsed(profile_path())["chores"]["rebirths"] == 1 and parsed(profile_path())["chores"]["chest_count"] == 1
    d = xploss.XpLoserDialog(frame, "Hero", nothing)
    try:
        d.max_deaths.SetValue(7)
        save(d)
    finally:
        d.Destroy()
    assert parsed(profile_path())["xp_loser"]["max_deaths"] == 7


def test_the_chores_window_still_drops_the_settings_of_earlier_versions(frame: Any) -> None:
    """PINNED: a Save of the chores window removes the names an older version used (it keeps every other key)."""
    from unclefarmer.gui import chores
    stable("Hero", {"attack_keys": ["j"], "pk_mode": 2})
    d = chores.ChoresDialog(frame, "Hero")
    try:
        save(d)
    finally:
        d.Destroy()
    block = dict(parsed(profile_path())["chores"], room_minutes=5, share="Bob", build_highland=True, bounty=True,
                 zz_newer_chore=1)
    stable("Hero", {"attack_keys": ["j"], "pk_mode": 2, "chores": block})
    d = chores.ChoresDialog(frame, "Hero")
    try:
        save(d)
    finally:
        d.Destroy()
    after = parsed(profile_path())["chores"]
    for old in ("room_minutes", "share", "build_highland", "bounty"):
        assert old not in after
    assert after["zz_newer_chore"] == 1


def test_the_bag_manager_saves_the_players_rules_exactly_as_they_were(frame: Any) -> None:
    from unclefarmer.gui import bagmanager
    mine = {"attack_keys": ["j"], "pk_mode": 2, "only_this_run": False, "bag_full_at": 90, "when_bag_full": "unload",
            "bag_rules": {"wolf fur": {"action": "sell", "keep": 3}, "fire shard": {"action": "throw", "keep": 0},
                          "zz newer": {"action": "keep", "keep": 1, "zz": 5}},
            "restock": [{"item": "Large Red Potion", "to": 20}], "gear_throw": ["crude", "common"], "gear_throw_minutes": 20,
            "zz_newer_setting": 1}
    before = stable("Hero", mine)
    d = bagmanager.BagManagerDialog(frame, "Hero")
    try:
        save(d)
    finally:
        d.Destroy()
    after = parsed(profile_path())
    assert SAID == []
    assert differences(before, after) == [], "something the player chose was lost or changed"
    assert after["bag_rules"] == before["bag_rules"] and after["zz_newer_setting"] == 1


# ---------------------------------------------------------------- the character settings and the Autopilot
TRIGGERS: dict[str, Any] = {
    "before": {"steps": [{"action": "sell_shards", "delay": 5.0, "enabled": True, "deterministic": True},
                         {"action": "script:Chores", "delay": 0.0, "enabled": False, "deterministic": False,
                          lostmark.KEY: "script:Chores"}]},
    "after": {"steps": [{"action": "clean_bag", "delay": 0.0, "enabled": True, "deterministic": False}]}}


def test_the_character_window_saves_every_setting_exactly_as_it_was(frame: Any) -> None:
    from unclefarmer.gui.profile import ProfileDialog
    mine = {"attack_keys": ["j", "y"], "pk_mode": 2, "attack_gap": 0.5, "hp_potion": "Large Red Potion", "hp_below": 60,
            "mp_use": True, "pets": [{"name": "Wolf", "use": True}], "skill_use": {"Fireball": "never"},
            "farm_talent_list": ["A"], "trigger_sequences": TRIGGERS, "autopilot_farm": "plan", "autopilot_plan": "Night",
            lostmark.DAY_KEY: "plan:Night", "gem_keep_arnebia": 12345, "only_this_run": False,
            "keyboard_profiles": {"Mounts": {"skills": {"1": "a"}, "profession": {}, "items": {}, "phrases": {},
                                             "prepare": {}}},
            "zz_newer_setting": {"b": [2]}}
    before = stable("Hero", mine)
    d = ProfileDialog(frame, "Hero")
    try:
        save(d)
    finally:
        d.Destroy()
    after = parsed(profile_path())
    assert SAID == []
    assert differences(before, after) == [], "something the player chose was lost or changed"
    assert gained_keys(before, after) == set()
    assert after["trigger_sequences"] == TRIGGERS and after[lostmark.DAY_KEY] == "plan:Night"


def test_the_character_window_writes_the_before_and_after_lists_out_of_the_old_ticks_once(frame: Any) -> None:
    """PINNED AS IT IS: a profile with no trigger_sequences (an older one) has its Before/After lists written out
    by the first OK, from the old ticks, in the order of the jobs; everything else stays."""
    from unclefarmer.engine import triggers
    from unclefarmer.gui.profile import ProfileDialog
    before = stable("Hero", {"attack_keys": ["j"], "pk_mode": 2, "sell_shards_after_farming": True,
                             "clean_bag_before_farming": True})
    d = ProfileDialog(frame, "Hero")
    try:
        save(d)
    finally:
        d.Destroy()
    after = parsed(profile_path())
    assert differences({k: v for k, v in before.items() if k != "trigger_sequences"}, after) == []
    assert [s["action"] for s in after["trigger_sequences"]["after"]["steps"] if s["enabled"]] == ["sell_shards"]
    assert [s["action"] for s in after["trigger_sequences"]["before"]["steps"] if s["enabled"]] == ["clean_bag"]
    assert [s["action"] for s in after["trigger_sequences"]["after"]["steps"]] == [job for job, _w in triggers.JOBS]
    first = raw(profile_path())
    d = ProfileDialog(frame, "Hero")
    try:
        save(d)
    finally:
        d.Destroy()
    assert raw(profile_path()) == first                     # and a second OK changes nothing at all


# Lists a newer version wrote: a step of a tool this version doesn't have, a key on a step, on a list and in the container,
# and a list of a kind it doesn't have
NEWER_TRIGGERS: dict[str, Any] = {
    "before": {"steps": [TRIGGERS["before"]["steps"][0],
                         {"action": "zz_newer_tool", "delay": 2.0, "enabled": True, "deterministic": True, "zz_step": [1]},
                         {**TRIGGERS["before"]["steps"][1], "zz_step": {"a": 1}}], "zz_list": {"a": 1}},
    "after": TRIGGERS["after"],
    "zz_stage": {"steps": [{"action": "zz_other"}]},
    "zz_container": 7}


def test_the_character_window_keeps_the_lists_a_newer_version_wrote(frame: Any) -> None:
    from unclefarmer.gui.profile import ProfileDialog
    before = stable("Hero", {"attack_keys": ["j"], "pk_mode": 2, "trigger_sequences": NEWER_TRIGGERS})
    for _round in range(2):
        d = ProfileDialog(frame, "Hero")
        try:
            save(d)
        finally:
            d.Destroy()
        assert parsed(profile_path())["trigger_sequences"] == NEWER_TRIGGERS
    assert SAID == [] and differences(before, parsed(profile_path())) == []


def test_the_autopilot_window_keeps_the_lists_a_newer_version_wrote(frame: Any) -> None:
    from unclefarmer.gui import autopilot
    mine = {"attack_keys": ["j"], "pk_mode": 2, "trigger_sequences": NEWER_TRIGGERS, "autopilot_farm": "plan",
            "autopilot_plan": "plan:Night", "autopilot_how": "lists", "autopilot_start": "manual", "autopilot_time": "06:30"}
    stable("Hero", mine)
    d = autopilot.AutopilotDialog(frame, "Hero", [("plan", "Night")], "plan:Night")
    try:
        save(d)
    finally:
        d.Destroy()
    assert parsed(profile_path())["trigger_sequences"] == NEWER_TRIGGERS


def test_the_advanced_window_leaves_the_profile_as_it_was(frame: Any) -> None:
    from unclefarmer.gui.profile import AdvancedDialog
    mine = {"attack_keys": ["j", "y"], "pk_mode": 2, "attack_gap": 0.5, "fight_timeout": 60.0, "use_travel_items": True,
            "smart_skills": False, "teleport_key": "shift+o", "action_menu_key": "lctrl+enter", "zz_newer_setting": 1}
    stable("Hero", mine)
    p = settings.load_profile("Hero")
    before = copy.deepcopy(dict(p))
    d = AdvancedDialog(frame, "Hero", p)
    try:
        save(d)
    finally:
        d.Destroy()
    assert SAID == []
    assert differences(before, dict(p)) == [], "the Advanced window changed a setting it was not asked to change"
    assert gained_keys(before, dict(p)) == set()


def test_the_autopilot_window_saves_the_players_day_exactly_as_it_was(frame: Any) -> None:
    from unclefarmer.gui import autopilot
    mine = {"attack_keys": ["j"], "pk_mode": 2, "trigger_sequences": TRIGGERS, "autopilot_farm": "plan",
            "autopilot_plan": "plan:Night", "autopilot_how": "lists", "autopilot_start": "manual",
            "autopilot_time": "06:30", "zz_newer_setting": 1}
    before = stable("Hero", mine)
    d = autopilot.AutopilotDialog(frame, "Hero", [("plan", "Night")], "plan:Night")
    try:
        save(d)
    finally:
        d.Destroy()
    after = parsed(profile_path())
    assert differences(before, after) == [], "something the player chose was lost or changed"
    assert after["trigger_sequences"] == TRIGGERS


def test_the_autopilot_window_writing_the_day_as_a_script_writes_the_same_script_every_time(frame: Any) -> None:
    from unclefarmer.engine import plan as plans
    from unclefarmer.gui import autopilot
    put(plans.path("Night"), PLAN)
    mine = {"attack_keys": ["j"], "pk_mode": 2, "trigger_sequences": TRIGGERS, "autopilot_farm": "plan",
            "autopilot_plan": "plan:Night", "autopilot_how": "script", "autopilot_start": "manual"}
    stable("Hero", mine)
    seen: list[tuple[bytes, dict[str, Any]]] = []
    for _round in range(2):
        d = autopilot.AutopilotDialog(frame, "Hero", [("plan", "Night")], "plan:Night")
        try:
            save(d)
        finally:
            d.Destroy()
        assert plans.script_names(), "no script of the day was written"
        seen.append((b"".join(raw(plans.script_path(n)) for n in plans.script_names()), parsed(profile_path())))
    assert seen[0] == seen[1], "a second Save of the Autopilot window changed the script or the profile"
    assert differences(mine, seen[1][1]) == []


# ---------------------------------------------------------------- the plans and the scripts
PLAN: dict[str, Any] = {
    "name": "Night", "rotation": "round", "stop_after_minutes": 90, "stop_at_clock": "", "stop_after_kills": 0,
    "stop_when_item": "", "stop_when_item_below": 0, "drop_keep_minutes": 20, "level_keep_xp": 0,
    "end": {"how": "start"},
    "spots": [{"map": 5121, "minutes": 40, "kills": 0, "drop_minutes": 0, "patrol": "random", "area": None, "only": "",
               "skip": "", "elites": "fight", "bosses": "seen", "points": [], "nogo": []},
              {"map": 5281, "minutes": 30, "kills": 0, "drop_minutes": 0, "patrol": "random", "area": [1, 2, 30, 40],
               "only": "", "skip": "", "elites": "avoid", "bosses": "avoid", "points": [], "nogo": [[5, 6, 3]]}]}


def test_the_plan_window_saves_the_players_plan_exactly_as_it_was(frame: Any) -> None:
    from unclefarmer.engine import plan as plans
    from unclefarmer.gui.plan import PlanDialog
    put(plans.path("Night"), PLAN)
    plans.save(plans.load("Night"))
    before = parsed(plans.path("Night"))
    d = PlanDialog(frame, plans.load("Night"), nothing)
    try:
        save(d)
    finally:
        d.Destroy()
    assert SAID == []
    assert parsed(plans.path("Night")) == before and differences(PLAN, before) == []


def test_the_farming_spot_window_returns_the_spot_as_it_was_with_the_keys_it_does_not_know(frame: Any) -> None:
    from unclefarmer.engine import plan as plans
    from unclefarmer.gui.plan import StepDialog
    spot = dict(PLAN["spots"][1], zz_spot_extra={"a": 1})
    d = StepDialog(frame, dict(spot), nothing)
    try:
        save(d)
        got = dict(d.step)
    finally:
        d.Destroy()
    assert SAID == []
    assert got == spot and differences(spot, got) == []
    assert set(plans.STEP_DEFAULTS) <= set(got)


def test_the_script_window_saves_the_text_the_player_wrote_exactly(frame: Any) -> None:
    from unclefarmer.engine import plan as plans
    from unclefarmer.gui.scripts import ScriptDialog
    text = "# my script\nstop_when bag(\"Large Red Potion\") < 10 : out of potions\n\nrepeat\n  farm map=5121 minutes=30\nend\n"
    path = plans.script_path("Chores")
    put(path, text, indent=None)
    d = ScriptDialog(frame, "Chores")
    try:
        assert d.text.GetValue().replace("\r\n", "\n") == text
        no_modal_loop(d)
        assert d.on_save(None) is True
    finally:
        d.Destroy()
    assert raw(path).decode().replace("\r\n", "\n") == text
    assert plans.script_names() == ["Chores"]


# ---------------------------------------------------------------- the schedules and the character chain
ONCE_ROW: dict[str, Any] = {
    "id": "a1", "item": "plan:Night", "character": "Hero", "repeat": "weekly", "time": "22:30", "date": "",
    "days": [0, 4], "enabled": True, "handled": "2026-12-20 22:30",
    "history": [{"due": "2026-12-20 22:30", "at": "2026-12-20 22:30", "outcome": "started", "detail": "ok"}]}
LATER = dt.datetime(2026, 12, 21, 12, 0)


def test_the_schedule_window_hands_back_the_schedule_as_it_was(frame: Any) -> None:
    from unclefarmer.gui import schedules
    items = [("plan", "Night"), ("script", "Chores")]
    d = schedules.EditScheduleDialog(frame, items, lambda item: item[1], ["Hero"], lambda: LATER, dict(ONCE_ROW))
    try:
        save(d)
        got = dict(d.fields)
    finally:
        d.Destroy()
    assert SAID == []
    assert {k: v for k, v in ONCE_ROW.items() if k not in ("id", "handled", "history")} == got


def test_a_schedule_saved_through_the_window_keeps_its_history_and_counts_from_now() -> None:
    """PINNED AS IT IS: saving a schedule from the window keeps its history, and what it handled moves up to now (an
    occurrence the change puts in the past is not run: Scheduler.update)."""
    path = os.path.join(os.path.dirname(paths.SETTINGS), "schedules.json")
    put(path, {"format": 1, "schedules": [ONCE_ROW]})
    sch = schedule.Scheduler(path)
    same = {k: v for k, v in ONCE_ROW.items() if k not in ("id", "handled", "history")}
    sch.update("a1", same, LATER)
    after = parsed(path)["schedules"][0]
    assert after["history"] == ONCE_ROW["history"] and after["handled"] == schedule.stamp(LATER)
    assert {k: v for k, v in after.items() if k != "handled"} == {k: v for k, v in ONCE_ROW.items() if k != "handled"}


def test_a_schedule_saved_through_the_window_keeps_the_keys_and_entries_this_version_does_not_know() -> None:
    path = os.path.join(os.path.dirname(paths.SETTINGS), "schedules.json")
    unusable: dict[str, Any] = {"id": "m", "item": "plan:Night", "character": "Hero", "repeat": "monthly", "time": "06:00"}
    newer: dict[str, Any] = {"format": 2, "zz": {"a": 1}, "schedules": [dict(ONCE_ROW, zz_row=[1, 2]), unusable]}
    put(path, newer)
    sch = schedule.Scheduler(path)
    same = {k: v for k, v in ONCE_ROW.items() if k not in ("id", "handled", "history")}
    sch.update("a1", same, LATER)
    after = parsed(path)
    assert after["zz"] == {"a": 1} and after["format"] == 2 and after["schedules"][1] == newer["schedules"][1]
    assert after["schedules"][0]["zz_row"] == [1, 2] and after["schedules"][0]["handled"] == schedule.stamp(LATER)


def test_the_chain_window_keeps_the_keys_and_rows_this_version_does_not_know(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import chain
    from unclefarmer.gui import chain as gui_chain
    path = os.path.join(os.path.dirname(paths.SETTINGS), "chain.json")
    monkeypatch.setattr(chain, "CHAIN_FILE", path)
    mine = {"format": 2, "end": "shutdown", "zz": 1, "rows": [
        {"profile": "Hero", "do": "plan", "plan": "Night", "zz_row": 2}, {"profile": "Dee", "do": "market"},
        {"profile": "Bob", "do": "autopilot"}]}
    put(path, mine)
    d = gui_chain.ChainDialog(frame, ["Hero", "Bob"], ["Night"])
    try:
        save(d)
    finally:
        d.Destroy()
    assert SAID == []
    assert parsed(path) == mine                                  # (the end it doesn't know too: the window shows "stay")


def test_the_chain_window_changing_what_a_row_does_keeps_that_rows_keys(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import chain
    from unclefarmer.gui import chain as gui_chain
    path = os.path.join(os.path.dirname(paths.SETTINGS), "chain.json")
    monkeypatch.setattr(chain, "CHAIN_FILE", path)
    put(path, {"format": 1, "end": "stay", "rows": [{"profile": "Hero", "do": "plan", "plan": "Night", "zz_row": 2}]})
    d = gui_chain.ChainDialog(frame, ["Hero"], ["Night", "Day"])
    try:
        d.rows = [chain.Row("Hero", "plan", "Day")]                # what Change... does: a new Row for the character
        save(d)
    finally:
        d.Destroy()
    assert parsed(path)["rows"] == [{"profile": "Hero", "do": "plan", "plan": "Day", "zz_row": 2}]


def test_the_chain_window_saves_the_chain_exactly_as_it_was(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import chain
    from unclefarmer.gui import chain as gui_chain
    path = os.path.join(os.path.dirname(paths.SETTINGS), "chain.json")
    monkeypatch.setattr(chain, "CHAIN_FILE", path)
    mine = {"format": 1, "end": "close", "rows": [
        {"profile": "Hero", "do": "plan", "plan": "Night"}, {"profile": "Bob", "do": "autopilot"},
        {"profile": "Ann", "do": "gather"},
        {"profile": "Cy", "do": "plan", "plan": "Day", lostmark.KEY: "plan:Day"}]}
    put(path, mine)
    d = gui_chain.ChainDialog(frame, ["Hero", "Bob", "Ann", "Cy"], ["Night", "Day"])
    try:
        save(d)
    finally:
        d.Destroy()
    assert SAID == []
    assert parsed(path) == mine


# ---------------------------------------------------------------- the keys, the transfer, the messages, the chat, the settings
def test_the_shortcuts_window_saves_the_table_exactly_as_it_was(frame: Any) -> None:
    from unclefarmer.gui.shortcutkeys import ShortcutsDialog
    table = shortcuts.defaults()
    table["run_start"] = shortcuts.Shortcut("F8", shortcuts.IN_GAMES)
    table["tools_gem"] = shortcuts.Shortcut("", shortcuts.IN_APP)
    shortcuts.save(table)
    before = raw(shortcuts.file_path())
    d = ShortcutsDialog(frame, shortcuts.load()[0])
    try:
        save(d)
    finally:
        d.Destroy()
    assert SAID == []
    assert shortcuts.load() == (table, []) and raw(shortcuts.file_path()) == before


def test_the_transfer_window_saves_the_settings_exactly_as_they_were(frame: Any) -> None:
    from unclefarmer.engine import transfer
    from unclefarmer.gui.transfer import TransferDialog
    hero, bob = "Hero\x1fS1\x1f7", "Bob\x1fS1\x1f8"                   # (the characters the bot logs in are identified)
    mine = {"payer": hero, "receiver": bob, "gear": 8400, "target": 4, "reserve": 100, "per_lap": 4,
            "payer_where": "city", "receiver_where": "gang:Disorder"}
    stable(hero, {"attack_keys": ["j"], "pk_mode": 2})
    stable(bob, {"attack_keys": ["j"], "pk_mode": 2})
    transfer.save_settings(mine)
    before = parsed(transfer.settings_path())
    d = TransferDialog(frame, [hero, bob])
    try:
        save(d)
    finally:
        d.Destroy()
    assert parsed(transfer.settings_path()) == before
    assert differences(mine, before) == []


def test_the_transfer_window_keeps_the_keys_of_a_newer_version_in_its_settings(frame: Any) -> None:
    from unclefarmer.engine import transfer
    from unclefarmer.gui.transfer import TransferDialog
    hero, bob = "Hero\x1fS1\x1f7", "Bob\x1fS1\x1f8"
    mine = {"payer": hero, "receiver": bob, "gear": 8400, "target": 4, "reserve": 100, "per_lap": 4,
            "payer_where": "city", "receiver_where": "gang:Disorder", "zz_newer": {"a": [1]}}
    stable(hero, {"attack_keys": ["j"], "pk_mode": 2})
    stable(bob, {"attack_keys": ["j"], "pk_mode": 2})
    put(transfer.settings_path(), mine)
    d = TransferDialog(frame, [hero, bob])
    try:
        save(d)
    finally:
        d.Destroy()
    assert parsed(transfer.settings_path()) == mine


def test_the_shortcuts_window_keeps_the_comments_and_the_lines_it_cant_use(frame: Any) -> None:
    from unclefarmer.gui.shortcutkeys import ShortcutsDialog
    table = shortcuts.defaults()
    table["run_start"] = shortcuts.Shortcut("F8", shortcuts.IN_GAMES)
    lines = shortcuts.render(table).splitlines()
    lines.insert(8, "# a note of mine")
    lines.insert(9, "queue_next = F9 = games")                       # (an action of a newer version)
    lines.append("")
    lines.append("free text, said at every start")
    put(shortcuts.file_path(), "\r\n".join(lines) + "\r\n", crlf=False)
    before = raw(shortcuts.file_path())
    loaded, problems = shortcuts.load()
    assert len(problems) == 2
    d = ShortcutsDialog(frame, loaded)
    try:
        save(d)
    finally:
        d.Destroy()
    assert SAID == []
    assert raw(shortcuts.file_path()) == before and shortcuts.load() == (loaded, problems)


def test_the_shortcuts_window_turns_a_duplicate_line_into_a_note_and_leaves_a_newer_versions_line(frame: Any) -> None:
    from unclefarmer.gui.shortcutkeys import ShortcutsDialog
    put(shortcuts.file_path(), "# mine\nrun_start = F5 = inapp\nqueue_next = F9 = games\nrun_start = F7 = inapp\n", crlf=True)
    loaded, problems = shortcuts.load()
    assert len(problems) == 2 and loaded["run_start"].keys == "F7"
    d = ShortcutsDialog(frame, loaded)
    try:
        save(d)
    finally:
        d.Destroy()
    assert SAID == []
    text = raw(shortcuts.file_path()).decode().replace("\r\n", "\n")
    assert text.startswith("# mine\n# run_start = F5 = inapp\nqueue_next = F9 = games\nrun_start = F7 = inapp\n")
    got, said = shortcuts.load()
    assert got == loaded and len(said) == 1 and "queue_next" in said[0]


def test_the_messages_window_saves_its_settings_and_lists_exactly_as_they_were(frame: Any) -> None:
    from unclefarmer import messages
    from unclefarmer.gui.messages import MessagesDialog
    s = settings.load_app()
    s.update(pm_replies="always", pm_trusted=["Bob"], pm_max_replies=3, pm_quiet_minutes=15, pm_delay=[2, 6],
             pm_away_note=True, pm_call_by_name=False)
    settings.save_app(s)
    messages.save_lines(messages.REPLIES_FILE, ["I'm away.", "Back soon, {name}!"])
    messages.save_lines(messages.GOODBYES_FILE, ["Bye!"])
    s = settings.load_app()
    mine = {k: v for k, v in s.items() if k.startswith("pm_")}
    files = (raw(messages.REPLIES_FILE), raw(messages.GOODBYES_FILE))
    d = MessagesDialog(frame, s)
    try:
        save(d)
    finally:
        d.Destroy()
    settings.save_app(s)
    after = parsed(paths.SETTINGS)
    assert SAID == []
    assert differences(mine, after) == [] and (raw(messages.REPLIES_FILE), raw(messages.GOODBYES_FILE)) == files


def test_the_messages_window_keeps_the_notes_of_the_player_in_the_lists(frame: Any) -> None:
    from unclefarmer import messages
    from unclefarmer.gui.messages import MessagesDialog
    replies = "# my replies\nI'm away.\n\n# kind ones\nBack soon, {name}!\n# (more later)\n"
    for path, text in ((messages.REPLIES_FILE, replies), (messages.GOODBYES_FILE, "# bye\nBye!\n")):
        put(path, text, indent=None)
        messages.save_lines(path, messages.replies() if path == messages.REPLIES_FILE else messages.goodbyes())
    files = (raw(messages.REPLIES_FILE), raw(messages.GOODBYES_FILE))
    assert files[0].decode().replace("\r\n", "\n") == replies
    d = MessagesDialog(frame, settings.load_app())
    try:
        save(d)
    finally:
        d.Destroy()
    assert SAID == [] and (raw(messages.REPLIES_FILE), raw(messages.GOODBYES_FILE)) == files


def test_the_chat_settings_window_leaves_the_settings_as_they_were(frame: Any) -> None:
    from unclefarmer.gui import chat
    s = settings.load_app()
    s.update(chat_filters=[{"name": "Trade", "words": ["buy"], "action": "hide"}], zz_newer_setting=[1])
    settings.save_app(s)
    s = settings.load_app()
    before = copy.deepcopy(dict(s))
    d = chat.ChatSettings(frame, s)
    try:
        save(d)
    finally:
        d.Destroy()
    assert SAID == []
    assert differences(before, dict(s)) == [], "the chat settings window changed a setting it was not asked to change"
    settings.save_app(s)
    assert differences(before, parsed(paths.SETTINGS)) == []


def test_the_chat_filter_window_hands_back_the_filters_as_they_were(frame: Any) -> None:
    from unclefarmer import chat_filters
    from unclefarmer.gui.chat_filters import FilterManager
    rules = chat_filters.load({"chat_filters": [
        {"id": "a" * 32, "mode": "contains", "text": "buy", "enabled": True, "case_sensitive": False},
        {"id": "b" * 32, "mode": "wildcard", "text": "WTS *", "enabled": False, "case_sensitive": True}]})
    given: list[list[chat_filters.Filter]] = []
    d = FilterManager(frame, rules, lambda: None, lambda line: "", lambda saved: given.append(saved) or True)
    try:
        save(d)
    finally:
        d.Destroy()
    assert SAID == [] and given == [rules]


def test_the_settings_window_saves_the_players_settings_exactly_as_they_were(frame: Any) -> None:
    from unclefarmer.gui.setup import SetupDialog
    s = settings.load_app()
    s.update(language="fr", speak=False, results_every=15, daily_stop=True, daily_stop_at="03:30", game_speech="always",
             check_updates=False, update_channel="dev", skip_version="9.9.9", shutdown_delay=90, zz_newer_setting=[1],
             last_runs={"Hero\x1fS1\x1f7": "plan:Night"}, sound_silencer=[{"id": 1, "name": "x", "muted": True}])
    settings.save_app(s)
    s = settings.load_app()
    before = copy.deepcopy(dict(s))
    d = SetupDialog(frame, s)
    try:
        save(d)
    finally:
        d.Destroy()
    assert SAID == []
    assert differences(before, dict(s)) == [], "the Settings window changed a setting it was not asked to change"
    settings.save_app(s)
    assert differences(before, parsed(paths.SETTINGS)) == []


def test_the_construction_scan_window_changes_nothing_by_being_opened_and_closed(frame: Any) -> None:
    from unclefarmer.gui import chores
    s = settings.load_app()
    s.update(construction_lines=True, construction_long=True)
    settings.save_app(s)
    before = raw(paths.SETTINGS)
    d = chores.ConstructionScanDialog(frame, True, settings.character_profile("Hero", 7, "S1"))
    d.Destroy()
    assert raw(paths.SETTINGS) == before


def test_the_keyboard_manager_changes_nothing_by_being_opened_and_closed(frame: Any) -> None:
    from unclefarmer.gui.keyboard import KeyboardDialog
    layout = {"skills": {"1": "a"}, "profession": {}, "items": {}, "phrases": {}, "prepare": {}}
    before = stable("Hero", {"attack_keys": ["j"], "pk_mode": 2, "keyboard_profiles": {"Mounts": layout}})
    raw_before = raw(profile_path())
    d = KeyboardDialog(frame, "Hero", 42)
    d.Destroy()
    assert raw(profile_path()) == raw_before and parsed(profile_path()) == before


def test_the_silencer_window_changes_nothing_by_being_opened_and_closed(frame: Any) -> None:
    from unclefarmer.gui.silencer import SilencerDialog
    s = settings.load_app()
    s.update(sound_silencer=[{"id": 12677, "name": "Ignition", "muted": True}], zz_newer_setting=1)
    settings.save_app(s)
    before = raw(paths.SETTINGS)
    d = SilencerDialog(frame, 42, "Hero", lambda: None, start_discovery=False)
    d.Destroy()
    assert raw(paths.SETTINGS) == before
