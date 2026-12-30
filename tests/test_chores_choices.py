"""The daily chores' choices: the assets a pet's rebirths stop at, one list for each chore made up to
twice a day, the donation after construction and feeding, and which places construction goes to first."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from conftest import as_bot

from test_chores import (
    EAST, TURRET, WALL, WEST, Entry, Game, cfg, head_pages, highland_game, npc, site_pages, trainer_pages,
    world as world,  # noqa: F401
)
from test_freeze_windows import SAID, frame as frame, parsed, profile_path, save, stable  # noqa: F401
from unclefarmer.engine import chores

CAMP = "Level 5 Magic Cannon Construction"


# ---------------------------------------------------------------------------------------- the pet's assets
def trainer(game: type[Game], free: int = 2) -> tuple[Game, dict[str, int]]:
    """A Pet Trainer whose pet "Pixie mimi" has 200 assets, one more after each rebirth."""
    pages, state = trainer_pages(free)
    return game(pages, {"pet_trainer": "trainer"}), state


def assets_shown(g: Game, shown: Callable[[], str | None]) -> None:
    """The pet's page shows shown() in place of its line of assets (None: no such line)."""
    page = g.pages["pet"]
    assert callable(page)

    def changed(h: Game) -> list[Entry]:
        rows: list[Entry] = []
        for text, action in page(h):
            if text.startswith("Current assets"):
                line = shown()
                if line is not None:
                    rows.append((line, None))
            else:
                rows.append((text, action))
        return rows
    g.pages["pet"] = changed


def run(g: Game, check_only: bool = False, **over: Any) -> str:
    settings: dict[str, Any] = {"pet_rebirth": True, "pet": "Pixie mimi", "rebirths": 2, **over}
    return chores.run(as_bot(g), cfg(**settings), check_only=check_only)[0][1]


def entry() -> dict[str, Any]:
    return chores.done_today("Hero").get("pet_rebirth") or {}


def test_the_rebirths_stop_as_soon_as_the_assets_reach_the_value(world: type[Game]) -> None:
    g, state = trainer(world)
    note = run(g, rebirth_stop=201)
    assert state["rebirths"] == 1 and not any("fee 50 diamonds" in text for text in g.chosen)
    assert note == ("Pixie mimi: free rebirths used: 1, assets 200 -> 201; "
                    "Pixie mimi: assets 201, at your value of 201 or more: no rebirth")
    assert entry()["stopped"] == {"pet": "Pixie mimi", "assets": 201} and "made" not in entry()
    assert run(g, rebirth_stop=201) == "already done today" and state["rebirths"] == 1


@pytest.mark.parametrize("stop", [200, 150, "200", " 200 "])
def test_a_pet_already_there_is_not_rebirthed(world: type[Game], stop: object) -> None:
    g, state = trainer(world)
    value = int(str(stop))
    assert run(g, rebirth_stop=stop) == "Pixie mimi: assets 200, at your value of %d or more: no rebirth" % value
    assert state["rebirths"] == 0 and entry()["stopped"] == {"pet": "Pixie mimi", "assets": 200}
    assert chores.due("Hero", cfg(pet_rebirth=True, pet="Pixie mimi", rebirth_stop=stop)) == []


@pytest.mark.parametrize("change", [{"rebirth_stop": 500}, {"rebirth_stop": 0}, {"rebirth_stop": ""},
                                    {"pet": "Frog tok"}, {"rebirth_stop": "much"}])
def test_a_higher_value_no_value_or_another_pet_is_due_again(world: type[Game], change: dict[str, Any]) -> None:
    g, _state = trainer(world)
    run(g, rebirth_stop=200)
    again = cfg(**{"pet_rebirth": True, "pet": "Pixie mimi", "rebirth_stop": 200, **change})
    assert chores.due("Hero", again) == ["pet_rebirth"]


def test_a_raised_value_makes_the_rest_and_forgets_the_stop(world: type[Game]) -> None:
    g, state = trainer(world)
    run(g, rebirth_stop=201)
    note = run(g, rebirth_stop=300)
    assert state["rebirths"] == 2 and note == "Pixie mimi: free rebirths used: 1, assets 201 -> 202"
    assert "stopped" not in entry() and run(g, rebirth_stop=201) == "already done today"


def test_a_stop_of_earlier_is_not_kept_on_a_day_s_end_for_another_reason(world: type[Game]) -> None:
    g, state = trainer(world)
    run(g, rebirth_stop=200)
    state["free"] = 0                                      # used by hand meanwhile
    assert run(g, rebirth_stop=999) == "Pixie mimi: no free rebirth left today"
    assert "stopped" not in entry() and "pet_rebirth" in chores.done_today("Hero")


def test_the_number_set_reached_is_kept_as_such_and_a_raised_one_looks_at_the_assets(world: type[Game]) -> None:
    g, state = trainer(world)
    assert run(g, rebirths=1, rebirth_stop=201) == "Pixie mimi: free rebirths used: 1, assets 200 -> 201"
    assert entry()["made"] == 1 and "stopped" not in entry()
    assert run(g, rebirths=2, rebirth_stop=201).endswith("at your value of 201 or more: no rebirth")
    assert state["rebirths"] == 1


@pytest.mark.parametrize("line", [None, "Current assets ??; mean value", "Current assets 1,234; mean value",
                                  "Current assets 1 234; mean value", "Current assets 20.5"])
def test_assets_that_cannot_be_read_are_not_rebirthed_when_a_value_is_set(world: type[Game],
                                                                          line: str | None) -> None:
    g, state = trainer(world)
    assets_shown(g, lambda: line)
    assert run(g, rebirth_stop=5000) == "Pixie mimi: assets not read: no rebirth (your value to stop at: 5000)"
    assert state["rebirths"] == 0 and chores.done_today("Hero") == {}          # tried again


def test_with_no_value_set_the_assets_need_not_be_read(world: type[Game]) -> None:
    g, state = trainer(world)
    assets_shown(g, lambda: None)
    assert run(g) == "Pixie mimi: free rebirths used: 2, assets not read -> not read"
    assert state["rebirths"] == 2


def test_assets_lost_after_a_rebirth_stop_the_next_one(world: type[Game]) -> None:
    g, state = trainer(world)
    assets_shown(g, lambda: None if state["rebirths"] else "Current assets 200; mean value")
    note = run(g, rebirth_stop=5000)
    assert state["rebirths"] == 1 and "pet_rebirth" not in chores.done_today("Hero")
    assert note == ("Pixie mimi: free rebirths used: 1, assets 200 -> not read; "
                    "Pixie mimi: assets not read: no rebirth (your value to stop at: 5000)")
    assert chores.made_today("Hero", "pet_rebirth").n == 1


@pytest.mark.parametrize("stop", ["much", "1,000", -1, True, 1.5, None, [300]])
def test_a_saved_value_that_cannot_be_read_rebirths_nothing(world: type[Game], stop: object) -> None:
    g, state = trainer(world)
    assert "can't be read" in run(g, rebirth_stop=stop)
    assert state["rebirths"] == 0 and g.talked == [] and chores.done_today("Hero") == {}


@pytest.mark.parametrize("stop", [200, 900])
def test_check_only_tells_the_stop_and_writes_nothing(world: type[Game], stop: int) -> None:
    g, state = trainer(world)
    note = run(g, check_only=True, rebirth_stop=stop)
    assert ("no rebirth" in note) is (stop == 200)
    assert state["rebirths"] == 0 and chores.done_today("Hero") == {}


def test_a_profile_saved_before_the_value_rebirths_as_before(world: type[Game]) -> None:
    g, state = trainer(world)
    old = chores.config({"chores": {"bank": False, "pet_rebirth": True, "pet": "mimi", "rebirths": 2}})
    chores.run(as_bot(g), old)
    assert state["rebirths"] == 2 and "stopped" not in entry()


def test_a_second_pet_appearing_after_a_rebirth_stops_there(world: type[Game]) -> None:
    g, state = trainer(world)
    g.pages["pets"] = lambda h: [("Please choose a pet", None), ("Pixie>><< mimi", "pet"),
                                 *([("Frog>><< mimi", None)] if state["rebirths"] else [])]
    note = run(g, pet="mimi")
    assert state["rebirths"] == 1 and "couldn't be checked: 2 pets answer" in note
    assert chores.made_today("Hero", "pet_rebirth").n == 1


# ---------------------------------------------------------------------------------------- the donation comes last
def gang_day(world: type[Game], arnebia: int) -> tuple[Game, dict[str, int], dict[str, int]]:
    donated: dict[str, int] = {}
    pages, builds = site_pages({WEST: 1, EAST: 1})
    g = world({**head_pages(donated), **pages}, {"gang_entrance": "gate"}, arnebia=arnebia)
    return g, builds, donated


def test_the_donation_is_after_construction_and_feeding() -> None:
    order = chores.CHORES
    assert order.index("construction") < order.index("feed") < order.index("donation")
    assert chores.due("Nobody", cfg(donation="10000", construction=2, feed=True)) == ["construction", "feed",
                                                                                   "donation"]


def test_what_construction_pays_is_there_for_the_donation(world: type[Game]) -> None:
    g, builds, donated = gang_day(world, arnebia=22000)    # 2000 above the reserve of 20000
    out = chores.run(as_bot(g), cfg(construction=2, donation="10000"))
    assert [c for c, _n in out] == ["construction", "donation"]
    assert builds == {WEST: 1, EAST: 1} and donated == {"donated": 10000} and g.arnebia == 24000


def test_stop_during_construction_leaves_the_donation_due(world: type[Game]) -> None:
    g, _builds, donated = gang_day(world, arnebia=100000)

    def stop(_g: Game) -> None:
        raise chores.Stopped("stopped by you", final=True)
    g.pages[WEST] = [(WEST, None), ("build", stop)]
    with pytest.raises(chores.Stopped):
        chores.run(as_bot(g), cfg(construction=2, donation="10000"))
    assert donated == {} and "donation" in chores.due("Hero", cfg(construction=2, donation="10000"))


def test_a_construction_that_fails_does_not_keep_the_donation_back(world: type[Game]) -> None:
    g, _builds, donated = gang_day(world, arnebia=100000)
    g.pages[WEST] = [(WEST, None), ("build", lambda h: h.say("Not enough gang contributions"))]
    g.pages[EAST] = [(EAST, None)]
    chores.run(as_bot(g), cfg(construction=2, donation="10000"))
    assert donated == {"donated": 10000} and "construction" not in chores.done_today("Hero")


# ---------------------------------------------------------------------------------------- which places first
def places(world: type[Game], levels: dict[str, float]) -> tuple[Game, list[tuple[int, str]], dict[str, int]]:
    extra, builds = site_pages({CAMP: 1, WEST: 1, EAST: 1})
    g, repairs = highland_game(world, {38: levels}, extra)
    g.view = hall = [npc(CAMP, 43, 15)]
    g.hall_view = hall
    return g, repairs, builds


def test_posts_and_camps_first_leave_the_damaged_highlands_for_later(world: type[Game]) -> None:
    g, repairs, builds = places(world, {TURRET: 90.0, WALL: 90.0})
    out = chores.run(as_bot(g), cfg(construction=2, build_first="posts"))
    assert repairs == [] and builds == {CAMP: 1, WEST: 1} and out[0][1] == "builds made: 2"
    assert "Highland Entrance" not in g.talked


def test_posts_and_camps_first_then_the_damaged_highland(world: type[Game]) -> None:
    g, repairs, builds = places(world, {TURRET: 90.0, WALL: 100.0})
    g.pages[WEST] = [(WEST, None)]                       # nothing to build at the posts today
    g.pages[EAST] = [(EAST, None)]
    chores.run(as_bot(g), cfg(construction=2, build_first="posts"))
    assert builds == {CAMP: 1} and repairs == [(38, TURRET)]


@pytest.mark.parametrize("first", ["highlands", "", None, "something newer"])
def test_any_other_setting_keeps_the_highlands_first(world: type[Game], first: object) -> None:
    g, repairs, builds = places(world, {TURRET: 90.0, WALL: 90.0})
    chores.run(as_bot(g), cfg(construction=2, build_first=first))
    assert repairs == [(38, TURRET), (38, WALL)] and builds == {}


def test_posts_first_with_nothing_else_still_repairs_the_highlands(world: type[Game]) -> None:
    g, repairs, _builds = places(world, {TURRET: 100.0, WALL: 100.0})
    chores.run(as_bot(g), cfg(construction=2, build_first="posts", build_cannon=False, build_supply=False,
                              build_posts=False))
    assert repairs == [(38, TURRET), (38, WALL)]         # at 100% too, as before


def test_posts_first_without_the_highlands_is_the_same_as_before(world: type[Game]) -> None:
    g, repairs, builds = places(world, {TURRET: 90.0, WALL: 90.0})
    chores.run(as_bot(g), cfg(construction=2, build_first="posts", build_highlands=False))
    assert repairs == [] and builds == {CAMP: 1, WEST: 1}


# ---------------------------------------------------------------------------------------- the window
def window(top: Any) -> Any:
    from unclefarmer.gui import chores as gui
    return gui.ChoresDialog(top, "Hero")


def saved() -> dict[str, Any]:
    return parsed(profile_path())["chores"]


@pytest.mark.parametrize("own,shown", [
    ({}, (0, 0, 0, 0)),
    ({"pet_rebirth": True, "pet": "mimi", "rebirths": 1, "contribution_chests": True, "chest_count": 5,
      "construction": 2, "build_first": "posts"}, (1, 2, 2, 1)),
    ({"pet_rebirth": False, "rebirths": 1, "contribution_chests": False, "chest_count": 1,
      "construction": 7, "build_first": "newer"}, (0, 0, 2, 0)),
])
def test_the_lists_show_what_older_versions_saved(frame: Any, own: dict[str, Any],
                                                  shown: tuple[int, int, int, int]) -> None:
    stable("Hero", {"chores": own})
    d = window(frame)
    try:
        lists = (d.rebirth, d.chests, d.construction, d.build_first)
        assert tuple(x.GetSelection() for x in lists) == shown
        assert d.rebirth.GetStrings() == ["None", "1 a day", "2 a day"] == d.construction.GetStrings()
        assert d.stop_at.GetValue() == ""
    finally:
        d.Destroy()


def test_the_lists_are_saved_in_the_keys_older_versions_read(frame: Any) -> None:
    stable("Hero", {"chores": {"pet_rebirth": True, "pet": "mimi", "rebirths": 1, "contribution_chests": True,
                               "chest_count": 1, "construction": 2}})
    d = window(frame)
    try:
        d.rebirth.SetSelection(0)
        d.chests.SetSelection(0)
        d.construction.SetSelection(0)
        save(d)
    finally:
        d.Destroy()
    kept = saved()                                              # off, the numbers kept
    assert (kept["pet_rebirth"], kept["rebirths"], kept["contribution_chests"], kept["chest_count"],
            kept["construction"]) == (False, 1, False, 1, 0)
    d = window(frame)
    try:
        d.rebirth.SetSelection(2)
        d.chests.SetSelection(2)
        d.construction.SetSelection(1)
        d.build_first.SetSelection(1)
        d.stop_at.SetValue(" 350 ")
        save(d)
    finally:
        d.Destroy()
    kept = saved()
    assert (kept["pet_rebirth"], kept["rebirths"], kept["contribution_chests"], kept["chest_count"],
            kept["construction"], kept["build_first"], kept["rebirth_stop"]) == (True, 2, True, 2, 1, "posts", 350)
    d = window(frame)
    try:
        assert d.stop_at.GetValue() == "350"
        d.stop_at.SetValue("")
        save(d)
    finally:
        d.Destroy()
    assert saved()["rebirth_stop"] == 0


@pytest.mark.parametrize("typed", ["much", "1,000", "0", "-5", "3.5"])
def test_a_value_that_is_no_number_is_not_saved(frame: Any, typed: str) -> None:
    stable("Hero", {"chores": {"pet_rebirth": True, "pet": "mimi", "rebirth_stop": 300}})
    d = window(frame)
    try:
        d.stop_at.SetValue(typed)
        d.bank.SetValue(False)
        save(d)
    finally:
        d.Destroy()
    assert any("whole number above 0" in line for line in SAID)
    assert saved()["rebirth_stop"] == 300 and saved().get("bank", True) is True


@pytest.mark.parametrize("kept", ["much", None])
def test_a_greyed_value_that_cannot_be_read_stops_nothing_from_being_saved(frame: Any, kept: object) -> None:
    stable("Hero", {"chores": {"pet_rebirth": False, "rebirth_stop": kept}})
    d = window(frame)
    try:
        assert d.stop_at.GetValue() == str(kept) and not d.stop_at.IsThisEnabled()
        d.bank.SetValue(False)
        save(d)
    finally:
        d.Destroy()
    assert SAID == [] and saved()["rebirth_stop"] == kept and saved()["bank"] is False


def test_rebirths_without_a_pet_are_not_saved(frame: Any) -> None:
    stable("Hero", {"chores": {}})
    d = window(frame)
    try:
        d.rebirth.SetSelection(1)
        save(d)
    finally:
        d.Destroy()
    assert any("set the free rebirths to None" in line for line in SAID)
    assert not saved().get("pet_rebirth")


def test_what_belongs_to_a_chore_set_to_none_is_greyed_and_kept(frame: Any) -> None:
    import wx
    stable("Hero", {"chores": {"pet_rebirth": True, "pet": "mimi", "rebirth_stop": 300, "construction": 2,
                               "build_first": "posts", "build_supply": False}})
    d = window(frame)
    try:
        building = (d.build_highlands, d.build_taken, d.build_cannon, d.build_supply, d.build_posts, d.build_first)

        def choose(ctrl: Any, i: int) -> None:
            ctrl.SetSelection(i)
            event = wx.CommandEvent(wx.wxEVT_CHOICE, ctrl.GetId())
            event.SetEventObject(ctrl)
            ctrl.GetEventHandler().ProcessEvent(event)

        def tick(ctrl: Any, on: bool) -> None:
            ctrl.SetValue(on)
            event = wx.CommandEvent(wx.wxEVT_CHECKBOX, ctrl.GetId())
            event.SetEventObject(ctrl)
            ctrl.GetEventHandler().ProcessEvent(event)
        assert all(x.IsThisEnabled() for x in (d.pet, d.stop_at, *building))
        choose(d.rebirth, 0)
        choose(d.construction, 0)
        assert not any(x.IsThisEnabled() for x in (d.pet, d.stop_at, *building))
        choose(d.construction, 1)
        assert d.build_first.IsThisEnabled()
        tick(d.build_highlands, False)                     # posts and camps only: no order to choose
        assert not d.build_first.IsThisEnabled()
        tick(d.build_highlands, True)
        tick(d.build_cannon, False)
        tick(d.build_posts, False)                         # highlands only
        assert not d.build_first.IsThisEnabled()
        save(d)
    finally:
        d.Destroy()
    kept = saved()
    assert (kept["pet"], kept["rebirth_stop"], kept["build_first"]) == ("mimi", 300, "posts")
