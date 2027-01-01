"""Labels that say what the bot really does: the windows built for real, with real saved profiles.

A label change is words only. These tests pin the words to the code behind them (the numbers a label
announces are the engine's own constants; the lists a label excludes are the ones the code excludes),
and pin the saved values to what they were: opening a window and saving it unchanged writes the same
choices, whatever the label says (old profiles, hand-edited values, a key a newer version added).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from conftest import returning

from unclefarmer import settings
from unclefarmer.engine import corpses, dungeon, profilecopy, xploss
from unclefarmer.gui import common

wx = pytest.importorskip("wx")

HERO = "Hero"


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    try:
        window = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


@pytest.fixture(autouse=True)
def no_modal_question(monkeypatch: pytest.MonkeyPatch) -> None:
    """A question or an error box in a window would wait for a click for ever: it fails the test instead."""
    from unclefarmer.gui import profile

    def refuse(_parent: Any, text: str, _title: str = "") -> bool:
        raise AssertionError("a window asked: %s" % text)
    for name in ("error", "ask", "info"):
        monkeypatch.setattr(profile, name, refuse)


def plain(label: str) -> str:
    return label.replace("&", "")


def field(ctrl: Any) -> str:
    """The label shown before a field (what a screen reader reads on entering it), without its Alt letter."""
    label = common.field_label(ctrl)
    assert label is not None
    return plain(label.GetLabel())


def walk(window: Any) -> Iterator[Any]:
    for child in window.GetChildren():
        yield child
        yield from walk(child)


def boxes_titled(window: Any) -> list[str]:
    return [c.GetLabel() for c in walk(window) if isinstance(c, wx.StaticBox)]


def character(frame: Any, **saved: Any) -> Any:
    """The character window of a profile saved with these values (Save doesn't close the test's window)."""
    from unclefarmer.gui.profile import ProfileDialog
    p = settings.load_profile(HERO)
    p.update(saved)
    settings.save_profile(HERO, p)
    d = ProfileDialog(frame, HERO)
    d.EndModal = returning(None)                 # type: ignore[method-assign]
    return d


def save_unchanged(d: Any) -> dict[str, Any]:
    """Press Save without touching anything, and read the profile file again."""
    try:
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    return settings.load_profile(HERO)


def advanced(frame: Any, p: dict[str, Any]) -> Any:
    from unclefarmer.gui.profile import AdvancedDialog
    d = AdvancedDialog(frame, HERO, p)
    d.EndModal = returning(None)                 # type: ignore[method-assign]
    return d


# ---------------------------------------------------------------- the death number
@pytest.mark.parametrize("saved, ticked, shown, kept", [
    ({"stop_on_deaths": True, "max_deaths": 3}, True, 3, (True, 3)),
    ({"stop_on_deaths": True, "max_deaths": 1}, True, 1, (True, 1)),
    ({"stop_on_deaths": True, "max_deaths": 999}, True, 999, (True, 999)),
    ({"stop_on_deaths": False, "max_deaths": 3}, False, 3, (False, 3)),
    # a hand-edited 0 with the stop on is "never", as before: unticked, 1 in the field, saved as such
    ({"stop_on_deaths": True, "max_deaths": 0}, False, 1, (False, 1)),
])
def test_the_death_boxes_keep_the_saved_values_under_their_new_labels(
        frame: Any, saved: dict[str, Any], ticked: bool, shown: int, kept: tuple[bool, int]) -> None:
    d = character(frame, **saved)
    assert plain(d.death_stop.GetLabel()) == "Stop at a death number I choose"
    assert field(d.max_deaths) == "Stop at death number:"
    assert d.death_stop.GetValue() is ticked and d.max_deaths.IsEnabled() is ticked
    assert d.max_deaths.GetValue() == shown
    assert (d.max_deaths.GetMin(), d.max_deaths.GetMax()) == (1, 999)
    again = save_unchanged(d)
    assert (again["stop_on_deaths"], again["max_deaths"]) == kept


def test_a_death_number_out_of_range_written_by_hand_still_opens_the_window(frame: Any) -> None:
    d = character(frame, stop_on_deaths=True, max_deaths=5000)
    try:
        assert 1 <= d.max_deaths.GetValue() <= 999
    finally:
        d.Destroy()


# ---------------------------------------------------------------- fighting page: how gear is repaired
REPAIR_ENTRIES = ["Toolboxes from the bag, else the blacksmith", "Toolboxes from the bag only", "No repair"]


@pytest.mark.parametrize("saved, shown, kept", [
    ("toolbox_smith", 0, "toolbox_smith"),
    ("toolbox", 1, "toolbox"),
    ("off", 2, "off"),
    ("hammer", 1, "toolbox"),       # a value of no choice: toolboxes only, as the bot reads it
])
def test_the_repair_choice_shows_the_saved_value_and_keeps_it(
        frame: Any, saved: str, shown: int, kept: str) -> None:
    d = character(frame, repair_with=saved)
    assert field(d.repair) == "Repair gear:"
    assert [d.repair.GetString(i) for i in range(d.repair.GetCount())] == REPAIR_ENTRIES
    assert d.repair.GetSelection() == shown
    assert save_unchanged(d)["repair_with"] == kept


@pytest.mark.parametrize("chosen, value", [(0, "toolbox_smith"), (1, "toolbox"), (2, "off")])
def test_the_repair_choice_saves_what_is_chosen(frame: Any, chosen: int, value: str) -> None:
    d = character(frame, repair_with="off" if chosen != 2 else "toolbox_smith")
    d.repair.SetSelection(chosen)
    assert save_unchanged(d)["repair_with"] == value


@pytest.mark.parametrize("old, shown", [("toolbox", 0), ("off", 2)])
def test_an_older_profiles_repair_box_opens_as_its_choice(frame: Any, old: str, shown: int) -> None:
    settings.save_profile(HERO, {"repair_with": old})        # as saved by a version with the check box
    d = character(frame)
    try:
        assert d.repair.GetSelection() == shown
    finally:
        d.Destroy()


# ---------------------------------------------------------------- fighting page: corpses, fight back
def test_the_corpse_labels_carry_the_engines_own_numbers(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    d = character(frame)
    walking, everything = plain(d.corpse_walk.GetLabel()), plain(d.corpse_all.GetLabel())
    d.Destroy()
    assert "up to 20 steps away and 30 steps of walking" in walking and "within 4.5 steps" in walking
    assert "every fresh corpse in sight" in everything
    assert "others only within 10 steps, up to 8 after each kill" in everything
    # a number changed in the engine changes the label: they can't drift apart
    monkeypatch.setattr(corpses, "WALK_REACH", 25.0)
    monkeypatch.setattr(corpses, "WALK_STEPS", 40)
    monkeypatch.setattr(corpses, "REACH", 5.5)
    monkeypatch.setattr(corpses, "OTHERS_REACH", 12.0)
    monkeypatch.setattr(corpses, "OTHERS_MOST", 6)
    d = character(frame)
    walking, everything = plain(d.corpse_walk.GetLabel()), plain(d.corpse_all.GetLabel())
    d.Destroy()
    assert "up to 25 steps away and 40 steps of walking" in walking and "within 5.5 steps" in walking
    assert "others only within 12 steps, up to 6 after each kill" in everything


def test_the_corpse_and_fight_back_choices_are_saved_as_they_were(frame: Any) -> None:
    d = character(frame, corpse_skill=True, corpse_walk=False, corpse_all=True, fight_back=False)
    assert not d.corpse_walk.GetValue() and d.corpse_all.GetValue() and not d.fight_back.GetValue()
    assert "walking (on a trip or to a monster)" in plain(d.fight_back.GetLabel())
    again = save_unchanged(d)
    assert (again["corpse_walk"], again["corpse_all"], again["fight_back"]) == (False, True, False)


# ---------------------------------------------------------------- potions
SCAN = {"maxhp": 30000,
        "hotkeys": [{"item": "Medium Red Potion", "count": 7, "key": "1"}],
        "bag": [{"name": "Medium Red Potion", "count": 7}, {"name": "Small Red Potion", "count": 12},
                {"name": "Large Red Potion", "count": 0}, {"name": "Small Blue Potion", "count": 3}]}


def test_a_bag_only_potion_is_not_said_to_wait_for_the_end_of_the_fight(frame: Any) -> None:
    d = character(frame, scan=SCAN)
    shown = list(d.potion_ui["hp"]["choice"].GetStrings())
    blue = list(d.potion_ui["mp"]["choice"].GetStrings())
    d.Destroy()
    assert "Small Red Potion (12, in the bag, not on a hotkey)" in shown
    assert "Large Red Potion (0, in the bag, not on a hotkey)" in shown          # an item at 0: said as it is
    assert "Medium Red Potion (7, key 1)" in shown                              # on a hotkey: the key, as before
    assert "Small Blue Potion (3, in the bag, not on a hotkey)" in blue
    assert not any("between fights" in text for text in shown + blue)


HEAL = ("With the heal skill box above ticked, a class that has one drinks red potions only below the HP set in "
        "Advanced, Low HP.")


def test_the_hp_plan_line_names_the_heal_skill_rule_and_mp_does_not(frame: Any) -> None:
    d = character(frame, scan=SCAN)
    try:
        d.show_potion("hp")
        d.show_potion("mp")
        hp, mp = d.potion_ui["hp"]["about"].GetValue(), d.potion_ui["mp"]["about"].GetValue()
        assert hp.endswith(HEAL) and "The bot drinks it as soon as that much HP is missing." in hp
        assert HEAL not in mp and "{" not in hp
        # a potion the game has not described yet takes the same sentence on its other path
        d.potion_ui["hp"]["values"][0] = "Strange Red Potion"
        d.potion_ui["hp"]["choice"].SetSelection(0)
        d.show_potion("hp")
        text = d.potion_ui["hp"]["about"].GetValue()
        assert "hasn't shown what it heals yet" in text and text.endswith(HEAL)
    finally:
        d.Destroy()


def test_no_hp_potion_on_the_hotkeys_gets_no_heal_skill_sentence(frame: Any) -> None:
    d = character(frame, scan={"maxhp": 30000, "hotkeys": [], "bag": []})
    try:
        d.show_potion("hp")
        text = d.potion_ui["hp"]["about"].GetValue()
        assert text.startswith("No HP potion on your hotkeys") and HEAL not in text
    finally:
        d.Destroy()


def test_the_potions_run_out_box_says_what_a_class_that_heals_does_and_saves_as_before(frame: Any) -> None:
    d = character(frame, stop_when_out_of_potions=False)
    label = plain(d.potions_out.GetLabel())
    assert not d.potions_out.GetValue()
    assert "not red ones for a healer with blue potions" in label
    assert "while a restock rule brings more" in label
    assert save_unchanged(d)["stop_when_out_of_potions"] is False


def test_practising_before_the_potion_stop_is_off_in_an_old_profile_and_saves_as_before(frame: Any) -> None:
    d = character(frame)
    assert not d.practise_out.GetValue() and d.practise_out.IsEnabled()
    label = plain(d.practise_out.GetLabel())
    assert "secret room" in label and "no potions needed" in label and "Daily chores" in label
    assert save_unchanged(d)["practise_when_out_of_potions"] is False


def test_practising_follows_the_potion_stop_box_and_is_saved_when_ticked(frame: Any) -> None:
    d = character(frame, stop_when_out_of_potions=False, practise_when_out_of_potions=True)
    assert d.practise_out.GetValue() and not d.practise_out.IsEnabled()     # nothing to do without the stop
    for on in (True, False, True):
        d.potions_out.SetValue(on)
        tick = wx.CommandEvent(wx.wxEVT_CHECKBOX, d.potions_out.GetId())
        tick.SetEventObject(d.potions_out)
        d.potions_out.GetEventHandler().ProcessEvent(tick)
        assert d.practise_out.IsEnabled() is on
    saved = save_unchanged(d)
    assert saved["practise_when_out_of_potions"] is True and saved["stop_when_out_of_potions"] is True


def test_the_follow_key_box_is_unticked_until_saved_ticked(frame: Any) -> None:
    d = character(frame)
    assert d.follow_arrows.GetLabel() == "Follow key walks with the movement keys" and not d.follow_arrows.GetValue()
    d.follow_arrows.SetValue(True)
    assert save_unchanged(d)["follow_arrows"] is True
    d = character(frame)
    assert d.follow_arrows.GetValue()
    d.follow_arrows.SetValue(False)
    assert save_unchanged(d)["follow_arrows"] is False


# ---------------------------------------------------------------- travel and the end of a run
@pytest.mark.parametrize("end_safe", [True, False])
@pytest.mark.parametrize("hearth", [True, False])
def test_the_ending_boxes_round_trip_in_all_four_combinations(frame: Any, hearth: bool, end_safe: bool) -> None:
    d = character(frame, end_with_hearthstone=hearth, end_safe=end_safe)
    assert d.end_hearth.GetValue() is hearth
    assert plain(d.end_hearth.GetLabel()).startswith(
        "To end on a map without monsters, go home with the hearthstone first")
    a = advanced(frame, settings.load_profile(HERO))
    try:
        assert a.end_safe.GetValue() is end_safe
        assert plain(a.end_safe.GetLabel()).startswith(
            "End on a map without monsters when the run began in a dungeon, at an unread place or where "
            "monsters spawn")
    finally:
        a.Destroy()
    again = save_unchanged(d)
    assert (again["end_with_hearthstone"], again["end_safe"]) == (hearth, end_safe)


def test_a_very_old_profile_without_the_hearthstone_key_has_the_box_unticked(frame: Any) -> None:
    settings.save_profile(HERO, {})                  # a file that holds none of the keys
    d = character(frame)
    try:
        assert d.end_hearth.GetValue() is False      # off unless the player ticks it
    finally:
        d.Destroy()


def test_the_fusion_beast_choice_says_walk_to_still_rides(frame: Any) -> None:
    d = character(frame)
    try:
        assert field(d.speed_beast) == "Travel on fusion beast (None: Walk to and poisoned ground still ride):"
    finally:
        d.Destroy()


# ---------------------------------------------------------------- the fallback readings
def test_the_back_up_settings_keep_their_limits_and_values(frame: Any) -> None:
    p = settings.load_profile(HERO)
    p.update(sheet_every=900, mp_check_every=20, attack_gap=0.5, stuck_limit=9)
    a = advanced(frame, p)
    try:
        assert field(a.sheet_every) == "When the agent can't read the character sheet, open it every (seconds):"
        assert field(a.mp_every) == (
            "When the agent can't ask for HP and MP, read MP near the potion mark every (seconds):")
        assert field(a.attack_gap) == "Pause between attack keys when skills can't be read, or none is ready (seconds):"
        assert field(a.stuck) == "Try every way out after this many stuck walks in a row (stop only if none works):"
        assert (a.sheet_every.GetMin(), a.sheet_every.GetMax()) == (10, 3600)
        assert (a.mp_every.GetMin(), a.mp_every.GetMax()) == (2, 120)
        assert (a.stuck.GetMin(), a.stuck.GetMax()) == (1, 50)
        a.on_ok(wx.CommandEvent())
    finally:
        a.Destroy()
    assert (p["sheet_every"], p["mp_check_every"], p["attack_gap"], p["stuck_limit"]) == (900, 20, 0.5, 9)


def test_a_null_sheet_interval_from_an_old_file_opens_at_the_default(frame: Any) -> None:
    from unclefarmer.gui.profile import AdvancedDialog
    settings.save_profile(HERO, {"sheet_every": None})
    d = AdvancedDialog(frame, HERO, settings.load_profile(HERO))
    try:
        assert d.sheet_every.GetValue() == 600
    finally:
        d.Destroy()


def test_reset_the_fighting_settings_still_puts_the_readings_back(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import profile as gui
    p = settings.load_profile(HERO)
    p.update(mp_check_every=60, attack_gap=1.0)
    asked: list[str] = []

    def yes(_parent: Any, text: str, _title: str = "") -> bool:
        asked.append(text)
        return True
    monkeypatch.setattr(gui, "ask", yes)
    monkeypatch.setattr(gui, "info", returning(None))
    a = advanced(frame, p)
    try:
        a.on_reset_fighting()
        a.on_ok(wx.CommandEvent())
    finally:
        a.Destroy()
    assert p["mp_check_every"] == settings.PROFILE_DEFAULTS["mp_check_every"]
    assert p["attack_gap"] == settings.PROFILE_DEFAULTS["attack_gap"]
    # the question names the choice, not the keys that target; and says whose keys stay
    assert "Target keys pick choice" in asked[0] and "the target keys" not in asked[0]
    assert "Your keys, bag, supplies and everything else stay as they are" in asked[0]


# ---------------------------------------------------------------- talents and medals
def test_the_talent_and_medal_boxes_say_when_they_apply_and_save_as_before(frame: Any) -> None:
    # (the "farm with" boxes stay unticked: ticked, Save asks for a scan's talent list first - a modal question)
    d = character(frame, farm_talents=False, talents_back=True, farm_medals=False, medals_back=True)
    assert plain(d.farm_talents.GetLabel()) == (
        "Change the talents for farming, at the nearest talent master, before a plan or script that farms sets out")
    assert plain(d.talents_back.GetLabel()).startswith(
        "Put the usual talents back when the run ends by itself in a town with a talent master")
    assert plain(d.farm_medals.GetLabel()).startswith(
        "Change the medals for farming, before a plan or script that farms sets out")
    assert plain(d.medals_back.GetLabel()) == "Put the usual medals back on when the run ends by itself, wherever it ends"
    again = save_unchanged(d)
    assert (again["farm_talents"], again["talents_back"], again["farm_medals"], again["medals_back"]) == \
        (False, True, False, True)


# ---------------------------------------------------------------- old files
def test_saving_the_changed_windows_unchanged_keeps_an_old_profile_whole(frame: Any) -> None:
    import json
    old = {"stop_on_deaths": True, "max_deaths": 4, "end_with_hearthstone": False, "corpse_walk": False,
           "future_key": {"kept": [1, 2, 3]}, "xp_loser": {"mode": "lose", "lose": 7000, "until_needed": 0}}
    settings.save_profile(HERO, dict(old))
    d = character(frame)
    save_unchanged(d)
    with open(settings.profile_path(HERO), encoding="utf-8") as f:
        raw = json.load(f)
    for key, value in old.items():
        assert raw[key] == value, key                  # nothing deleted, nothing renamed, nothing reinterpreted


# ---------------------------------------------------------------- the copy lists
def test_the_copy_labels_match_the_keys_that_are_copied() -> None:
    from unclefarmer.gui.profile import COPY_PARTS
    assert [k for k, _label in COPY_PARTS] == ["before", "after", "fighting", "team"]
    # what the fighting label says it leaves out is what the code leaves out: if one of these is added to
    # FIGHTING_KEYS, the label (and the guide) must change with it
    left_out = {"pk_mode", "set_modes", "fight_beast", "walk_diagonal", "stop_on_deaths", "max_deaths",
                "use_resurrection_crystal", "panic_below", "panic_after", "stop_on_panic", "flee_on_panic",
                "rest_below", "rest_until", "defend_below", "emergency_below", "heal_below", "heal_potion_below",
                "corpse_skill", "corpse_walk", "corpse_all", "corpse_keep_vitality", "boss_distance",
                "open_chests", "chest_hunt_minutes", "no_kill_minutes", "stuck_limit", "xp_cards"}
    assert not left_out & set(profilecopy.FIGHTING_KEYS)
    assert not [k for k in profilecopy.FIGHTING_KEYS if k.endswith("_key") or k in ("attack_keys", "target_keys")]
    label = dict(COPY_PARTS)["fighting"]
    for word in ("keys", "PK mode", "deaths", "low HP", "corpses", "bosses", "chests"):
        assert word in label
    assert not [k for k in profilecopy.TEAM_KEYS if k.startswith("team_hunt")]
    assert dict(COPY_PARTS)["team"] == "Team settings (not Team Monster Hunting)"


def test_the_copy_report_lines_say_what_was_set(frame: Any) -> None:
    d = character(frame)
    try:
        theirs = {"fight_locked": True, "attack_gap": 0.6, "team_accept": True, "team_hunt": True}
        lines = d.copy_parts(theirs, ["fighting", "team"], replace=False, with_skills=True)
        assert lines == ["Attack settings and skill use: set as theirs",
                         "Team settings: set as theirs (not Team Monster Hunting)"]
        assert d.p["attack_gap"] == 0.6 and not d.p.get("team_hunt")           # the hunt stays as it was
        lines = d.copy_parts(theirs, ["fighting"], replace=False, with_skills=False)
        assert lines == ["Attack settings: set as theirs, but not each skill's use"]
    finally:
        d.Destroy()


def test_the_copy_dialog_says_how_applies_to_lists_and_supplies(frame: Any) -> None:
    from unclefarmer.gui.copyfrom import CopyFromDialog
    d = CopyFromDialog(frame, ["A", "B"], [("combat", "Combat")])
    try:
        assert field(d.how) == "How, for lists and supplies:"
        assert d.picked() == ("A", ["combat"], False)                           # the first choice is still "add"
    finally:
        d.Destroy()


# ---------------------------------------------------------------- the team tab
def test_the_team_hunting_group_says_it_works_only_while_farming(frame: Any) -> None:
    d = character(frame, team_hunt=False, team_hunt_subscribe=True, follow_distance=3)
    # the group keeps its short title (a screen reader reads a title again each time the focus comes in); the
    # restriction is a box of its own, read-only, in front of the group's first choice
    assert "Team Monster Hunting" in boxes_titled(d)
    assert not [t for t in boxes_titled(d) if t.startswith("Team Monster Hunting (")]
    controls = list(walk(d))
    assert [c.GetLabel() for c in controls if isinstance(c, wx.StaticText) and c.GetLabel() == "When it is used:"] == [
        "When it is used:"]
    notes = [c for c in controls if isinstance(c, wx.TextCtrl) and c.GetValue().startswith("only while farming;")]
    assert [(n.GetValue(), n.IsEditable()) for n in notes] == [
        ("only while farming; never while following a player or in a dungeon", False)]
    assert d.team_ui["hunt_subscribe"].GetValue() is True
    assert field(d.team_ui["follow"]["distance"]) == (
        "Keep this many tiles from the player (a healer keeps within its heal's reach minus 1):")
    again = save_unchanged(d)
    assert again["team_hunt_subscribe"] is True and again["follow_distance"] == 3


# ---------------------------------------------------------------- the triggers' "must succeed"
def test_the_trigger_box_says_must_succeed_and_the_file_key_is_the_old_one(frame: Any) -> None:
    from unclefarmer.engine import triggers
    from unclefarmer.gui.triggers import SequenceEditor, StepEditor
    d = StepEditor(frame, triggers.step("restock", deterministic=True))
    try:
        assert plain(d.strict.GetLabel()) == "Must succeed: stop the sequence if this action fails"
        assert d.strict.GetValue() is True
        assert d.read()["deterministic"] is True                                 # the key of the file is unchanged
        d.strict.SetValue(False)
        assert d.read()["deterministic"] is False
    finally:
        d.Destroy()
    ed = SequenceEditor(frame, {"steps": [triggers.step("restock", deterministic=True),
                                          triggers.step("clean_bag")]})
    try:
        rows = list(ed.list.GetStrings())
        assert rows[0].endswith("must succeed: Yes") and rows[1].endswith("must succeed: No")
        assert not any("eterministic" in r for r in rows)
        assert ed.value()["steps"][0]["deterministic"] is True
    finally:
        ed.Destroy()


# ---------------------------------------------------------------- the XP loser's modes
def test_the_xp_loser_modes_keep_their_order_and_names_and_say_each_pass(frame: Any,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    assert xploss.MODES == ("until", "lose", "worth")                     # the keys a file holds
    assert len(xploss.MODE_NAMES) == len(xploss.MODES) == 3
    until, lose, worth = xploss.MODE_NAMES
    assert "goal in total" in until and "on each pass" in lose and "each time the tool runs" in lose
    assert worth.startswith("as much as is worth it")
    from unclefarmer.gui import xploss as window
    monkeypatch.setattr(window.wx, "MessageBox", returning(None))
    for mode in xploss.MODES:
        p = settings.load_profile(HERO)
        p["xp_loser"] = {"mode": mode, "until_needed": 30000, "lose": 5000, "max_deaths": 40}
        settings.save_profile(HERO, p)
        d = window.XpLoserDialog(frame, HERO, returning({"self": {"sheet": {"xp_needed": 40000}}}))
        d.EndModal = returning(None)                                      # type: ignore[method-assign]
        try:
            assert xploss.MODES[d.mode.GetSelection()] == mode
            assert [d.mode.GetString(i) for i in range(3)] == list(xploss.MODE_NAMES)
            d.done(wx.ID_OK)
        finally:
            d.Destroy()
        kept = settings.load_profile(HERO)["xp_loser"]
        assert kept["mode"] == mode and kept["until_needed"] == 30000 and kept["lose"] == 5000


def test_a_lose_goal_is_worked_out_again_at_every_pass_and_until_is_absolute() -> None:
    # what the labels promise, with the engine's own function: "lose" is counted from where the pass starts
    cfg = {"mode": "lose", "lose": 5000, "until_needed": 30000}
    assert xploss.goal(cfg, 40000) == 45000
    assert xploss.goal(cfg, 45000) == 50000          # the next pass: the same amount lost again
    cfg["mode"] = "until"
    assert xploss.goal(cfg, 40000) == 30000 and xploss.goal(cfg, 45000) == 30000


# ---------------------------------------------------------------- the tools
def test_the_dungeon_pet_food_row_says_what_the_empty_choice_means(frame: Any) -> None:
    from unclefarmer.gui.dungeon import DungeonDialog
    p = settings.load_profile(HERO)
    p["dungeon"] = {"supplies": {"pet_food": {"item": "Pet Rice Roll", "min": 3}, "hp": {"item": "Odd Potion"}}}
    settings.save_profile(HERO, p)
    d = DungeonDialog(frame, HERO, returning(None))
    try:
        assert set(d.rows) == set(dungeon.SUPPLIES)
        for kind in dungeon.SUPPLIES:
            first = "The character's usual pet food" if kind == "pet_food" else \
                "What is on the hotkey (else the strongest in the bag)"
            assert d.rows[kind][0].GetString(0) == first, kind
        choice, _count, names = d.rows["pet_food"]
        assert "Pet Rice Roll" in names and choice.GetSelection() == names.index("Pet Rice Roll") + 1
        assert "Odd Potion" in d.rows["hp"][2]                                 # a name unknown to the data is added
    finally:
        d.Destroy()
    p = settings.load_profile(HERO)
    p["dungeon"] = {"supplies": {"pet_food": {"item": "", "min": 3}}}
    settings.save_profile(HERO, p)
    d = DungeonDialog(frame, HERO, returning(None))
    try:
        assert d.rows["pet_food"][0].GetSelection() == 0                       # "" is the first entry, as before
    finally:
        d.Destroy()


def test_the_full_bag_page_says_who_uses_the_limit_and_keeps_its_values(frame: Any) -> None:
    from unclefarmer.gui.bagmanager import BagManagerDialog
    p = settings.load_profile(HERO)
    p.update(bag_full_at=80, gear_throw_minutes=45)
    settings.save_profile(HERO, p)
    d = BagManagerDialog(frame, HERO)
    d.EndModal = returning(None)                                           # type: ignore[method-assign]
    try:
        assert field(d.full_at) == "The bag is full at (% of its load; crafting and gathering outside use it too):"
        assert (d.full_at.GetMin(), d.full_at.GetMax()) == (30, 100)
        assert field(d.gear_minutes) == "Every this many minutes, and when the bag is full:"
        assert (d.full_at.GetValue(), d.gear_minutes.GetValue()) == (80, 45)
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    kept = settings.load_profile(HERO)
    assert (kept["bag_full_at"], kept["gear_throw_minutes"]) == (80, 45)


def test_an_old_file_with_no_full_bag_limit_opens_at_the_whole_load(frame: Any) -> None:
    from unclefarmer.gui.bagmanager import BagManagerDialog
    settings.save_profile(HERO, {"bag_full_at": None})
    d = BagManagerDialog(frame, HERO)
    try:
        assert d.full_at.GetValue() == 100
    finally:
        d.Destroy()


def test_the_enhancer_limit_is_about_a_piece_and_keeps_its_value(frame: Any) -> None:
    from unclefarmer.gui.crafting import EnhancerDialog
    p = settings.load_profile(HERO)
    p["enhancer"] = {"max_fails": 7}
    settings.save_profile(HERO, p)
    with EnhancerDialog(frame, HERO) as d:
        assert field(d.max_fails) == "Give up a piece after this many failures in a row (then the next piece):"
        assert d.max_fails.GetValue() == 7 and (d.max_fails.GetMin(), d.max_fails.GetMax()) == (1, 100)


def test_the_buy_collection_labels_say_the_whole_collection_is_sold(frame: Any) -> None:
    from unclefarmer.engine import buycollection as bc
    from unclefarmer.gui.buycollection import HEAVY_LABELS, BuyCollectionDialog
    p = settings.load_profile(HERO)
    p["buy_collection"] = {"items": ["Milkfish"], "sell_after": True, "when_heavy": "sell"}
    settings.save_profile(HERO, p)
    d = BuyCollectionDialog(frame, HERO)
    try:
        assert plain(d.sell_after.GetLabel()) == (
            "Sell all the bag's collection of the kinds bought to the town's buyers when done (except what you keep)")
        assert d.sell_after.GetValue() is True
        assert len(HEAVY_LABELS) == len(bc.WHEN_HEAVY) == 2                 # the choice's order is the file's
        assert d.when_heavy.GetSelection() == bc.WHEN_HEAVY.index("sell")
        assert "except what you keep" in d.when_heavy.GetString(1)
        assert d.when_heavy.GetString(0) == "Stop buying"
    finally:
        d.Destroy()


def test_the_gathering_box_says_it_stores_when_the_storehouse_box_is_ticked(frame: Any) -> None:
    from unclefarmer.gui.gathering import GatheringDialog
    d = GatheringDialog(frame, HERO, returning(None))
    try:
        assert plain(d.sell_before_outside.GetLabel()) == (
            "Always sell the gathering before going outside (stored instead when the Storehouse box above is ticked)")
    finally:
        d.Destroy()


def test_the_chores_box_says_a_plan_or_script_run_and_keeps_its_key(frame: Any) -> None:
    from unclefarmer.gui.chores import ChoresDialog
    p = settings.load_profile(HERO)
    p["chores"] = {"before_farming": True}
    settings.save_profile(HERO, p)
    d = ChoresDialog(frame, HERO)
    try:
        assert plain(d.before.GetLabel()) == (
            "At the start of every plan or script run, first do the day's chores not done yet")
        assert d.before.GetValue() is True
    finally:
        d.Destroy()


# ---------------------------------------------------------------- the day, the messages
def test_the_plan_says_the_daily_stop_also_stops_it(frame: Any) -> None:
    from unclefarmer.engine import plan as plans
    from unclefarmer.gui.plan import PlanDialog
    new_plan = dict(plans.PLAN_DEFAULTS, name="Plan", spots=[], end={"how": "start"})
    d = PlanDialog(frame, new_plan, returning(None))
    try:
        everything = list(walk(d))
        at = [i for i, c in enumerate(everything)
              if isinstance(c, wx.StaticText) and c.GetLabel() == "It also stops by itself:"]
        assert len(at) == 1
        note = next(c for c in everything[at[0]:] if isinstance(c, wx.TextCtrl))     # the text under its label
        assert note.IsEditable() is False
        assert note.GetValue().startswith("at the daily stop time, set in File, Settings, Farming day;")
        assert "All but the daily stop are set per character" in note.GetValue()
    finally:
        d.Destroy()


def test_the_after_stop_group_keeps_its_title_and_choices(frame: Any) -> None:
    from unclefarmer.gui.setup import SetupDialog
    old = {k: v for k, v in settings.load_app().items() if k != "after_stop"}      # a settings.json with no choice yet
    d = SetupDialog(frame, old)
    try:
        assert "When farming stops by itself (never after you press Stop)" in boxes_titled(d)
        assert d.after.GetCount() == 3 and d.after.GetSelection() == 0             # "Do nothing"
        assert d.after.GetString(0) == "Do nothing"
    finally:
        d.Destroy()


def test_the_export_message_names_what_travels_and_what_stays() -> None:
    from unclefarmer.gui.mainparts.editing import export_done
    text = export_done("Hero", "C:/files/hero.json")
    assert text.startswith("Settings for Hero were exported to:\nC:/files/hero.json\n\n")
    for word in ("combat", "key", "potion", "bag", "pet", "travel", "restock", "the team", "the talents",
                 "the medals", "Before farming and After farming lists", "the Autopilot's choices"):
        assert word in text, word
    # everything the export drops is named as staying with the character: a new character-specific key
    # makes this fail until it is mapped to the words that say it
    said = {"scan": "own scan", "hearth_home": "hearthstone location", "login_email": "saved account",
            "gathering_areas": "gathering places", "gathering_refused": "gathering places",
            "autopilot_schedule": "daily schedule",
            # the note that the Autopilot day's plan was deleted (engine/lost.py) belongs to that daily start
            # (it is what turned it off) and stays with it: "the Autopilot's daily schedule" says it
            "autopilot_lost_item": "daily schedule"}
    unsaid = {k for k in settings.CHARACTER_SPECIFIC_PROFILE_KEYS if k not in said}
    assert all(k.startswith("_") for k in unsaid), unsaid                        # (only the file's own identity)
    stays = text.split("It doesn't contain", 1)[1]
    for key, words in said.items():
        assert words in stays, key
