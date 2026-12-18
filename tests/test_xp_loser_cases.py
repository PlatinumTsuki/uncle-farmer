"""The "what if" cases of the XP loser: what a save writes while it runs (settings.set_for_now),
and the goal kept in the script's place when a run is carried on.
"""

from __future__ import annotations

from typing import Any

import pytest

from unclefarmer import settings
from unclefarmer.engine import script, xploss
from unclefarmer.engine.bot import Stopped
from conftest import as_bot, returning
from test_xploss import Game
from test_xp_loser_profile import game_on_a_saved_profile, pretend_world, run  # noqa: F401  # pyright: ignore[reportUnusedImport]
from test_xp_loser_amount import Scripted

KEPT = ("fight_back", "smart_skills", "pk_mode", "stop_on_deaths", "stop_when_out_of_potions")


def file_choices() -> dict[str, Any]:
    p = settings.load_profile("Hero")
    return {k: p[k] for k in KEPT}


MINE = {"fight_back": True, "smart_skills": True, "pk_mode": 1, "stop_on_deaths": True,
        "stop_when_out_of_potions": True}


def test_stop_in_the_middle_puts_everything_back(pretend_world: None) -> None:   # noqa: F811
    g = game_on_a_saved_profile()

    def stop() -> None:
        g.stop_event.set()
    g.on_the_way = stop
    with pytest.raises(Stopped):
        run(g)
    assert {k: g.p[k] for k in KEPT} == MINE and file_choices() == MINE
    settings.save_profile("Hero", g.p)                       # a later save writes none of it either
    assert file_choices() == MINE


def test_a_crash_in_the_middle_puts_everything_back(pretend_world: None) -> None:   # noqa: F811
    g = game_on_a_saved_profile()

    def boom() -> None:
        raise RuntimeError("the link broke")
    g.on_the_way = boom
    with pytest.raises(RuntimeError):
        run(g)
    assert {k: g.p[k] for k in KEPT} == MINE and file_choices() == MINE


def test_a_value_changed_but_not_yet_saved_is_still_saved_later() -> None:
    settings.save_profile("Hero", settings.load_profile("Hero"))
    p = settings.load_profile("Hero")
    p["chase_range"] = 17                                    # changed, not saved yet
    p["fight_back"] = False                                  # ... even a key the run overrides
    back = settings.set_for_now(p, xploss.DYING)
    settings.save_profile("Hero", p)
    assert settings.load_profile("Hero")["chase_range"] == 17
    assert settings.load_profile("Hero")["smart_skills"] is True
    back()
    settings.save_profile("Hero", p)
    assert settings.load_profile("Hero")["fight_back"] is False


def test_a_plain_dict_gets_its_keys_and_absences_back() -> None:
    p: dict[str, Any] = {"pk_mode": 2}
    back = settings.set_for_now(p, xploss.DYING)
    assert p["pk_mode"] == xploss.ALL_MODE
    back()
    assert p == {"pk_mode": 2}


def test_an_empty_or_missing_character_name_saves_nothing_of_the_run(pretend_world: None) -> None:   # noqa: F811
    g = game_on_a_saved_profile()
    g.save_profile = None                                    # a bot with nothing to save to
    assert run(g) == "done"
    assert file_choices() == MINE


def test_another_character_s_file_is_not_touched(pretend_world: None) -> None:   # noqa: F811
    other = settings.load_profile("Bob")
    other["pk_mode"] = 3
    settings.save_profile("Bob", other)
    run(game_on_a_saved_profile())
    assert settings.load_profile("Bob")["pk_mode"] == 3


def carried_on(first_cfg: dict[str, Any], then_cfg: dict[str, Any], xp_then: int | None = None,
               level_then: int | None = None) -> Scripted:
    """lose_xp interrupted after 2 deaths of 500, then carried on."""
    first = Scripted(xp=1000, loss=500)
    first.p["xp_loser"] = first_cfg
    runner = script.Runner(as_bot(first), "lose_xp\n")
    rows: list[dict[str, Any]] = []
    die = first.handle_death

    def lose_the_game() -> None:
        try:
            die()
        finally:
            if first.deaths == 2:
                row = runner.position()
                assert row is not None
                rows.append(row)
                first.stop_event.set()
    first.handle_death = lose_the_game                      # type: ignore[method-assign]
    with pytest.raises(Stopped):
        runner.run()
    again = Scripted(xp=first.xp if xp_then is None else xp_then, loss=500)
    if level_then is not None:
        sheet = again.refresh_sheet
        again.refresh_sheet = lambda force=False: {**(sheet(force) or {}), "level": level_then}   # type: ignore[method-assign]
    again.p["xp_loser"] = then_cfg
    carried = script.Runner(as_bot(again), "lose_xp\n")
    carried.resume_from(rows[0])
    carried.run()
    return again


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(xploss.pets, "recall", returning(None))
    monkeypatch.setattr(xploss.beasts, "off", returning(None))
    monkeypatch.setattr(xploss.town, "nearest", returning(None))
    monkeypatch.setattr(xploss.atlas, "safe_zones", returning([]))
    monkeypatch.setattr(xploss, "attack_key", returning(("j", None, None)))


LOSE = {"mode": "lose", "lose": 1500, "where": "guard", "stop_small": False}


def test_carried_on_after_the_amount_was_changed_takes_the_new_one(world: None) -> None:
    g = carried_on(LOSE, {**LOSE, "lose": 500})
    assert g.xp == 2000 + 500 and g.deaths == 1


def test_carried_on_on_a_new_level_takes_a_new_goal(world: None) -> None:
    g = carried_on(LOSE, LOSE, xp_then=1000, level_then=70)
    assert g.xp == 1000 + 1500


def test_carried_on_when_already_lost_presses_nothing(world: None) -> None:
    g = carried_on(LOSE, LOSE, xp_then=2600)
    assert g.deaths == 0 and g.pressed == []


def test_each_turn_of_a_loop_still_loses_the_amount(world: None) -> None:
    g = Scripted(xp=1000, loss=500)
    g.p["xp_loser"] = dict(LOSE, lose=500)
    script.Runner(as_bot(g), "repeat 2\n  lose_xp\nend\n").run()
    assert g.deaths == 2


def test_a_row_saved_by_the_old_version_has_no_goal_and_still_loads(world: None) -> None:
    g = Scripted(xp=1000, loss=500)
    g.p["xp_loser"] = dict(LOSE, lose=500)
    runner = script.Runner(as_bot(g), "lose_xp\n")
    runner.resume_from({"path": [{"i": 0}], "vars": {}, "minutes": 1.0, "kills": 0})
    runner.run()
    assert g.deaths == 1


def test_check_only_keeps_no_goal(world: None) -> None:
    g = Scripted(xp=1000, loss=500)
    place: dict[str, Any] = {"i": 0}
    xploss.run(as_bot(g), dict(xploss.DEFAULTS, **LOSE), True, place)
    assert "xp_goal" not in place


def test_the_real_game_still_stands_in() -> None:
    assert issubclass(Scripted, Game)


def test_a_file_broken_during_the_run_is_written_without_the_run_s_values() -> None:
    settings.save_profile("Hero", settings.load_profile("Hero"))
    p = settings.load_profile("Hero")
    back = settings.set_for_now(p, xploss.DYING)
    with open(settings.profile_path("Hero"), "w", encoding="utf-8") as f:
        f.write("{ broken")
    settings.save_profile("Hero", p)                         # written whole: the player's values
    back()
    assert settings.load_profile("Hero")["smart_skills"] is True
    assert settings.load_profile("Hero")["pk_mode"] == 1


def test_the_elf_s_teleports_go_off_for_the_run_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(xploss.teleskill, "skills", returning({"Elven Teleportation"}))
    monkeypatch.setattr(xploss.teleskill, "places", returning([]))
    g = game_on_a_saved_profile()
    was = g.p["use_teleport_skills"]
    back = settings.set_for_now(g.p, xploss.DYING)
    r = xploss._Run(as_bot(g), dict(xploss.DEFAULTS, where="village"))  # pyright: ignore[reportPrivateUsage]
    r.skip_elf_teleports()
    assert g.p["use_teleport_skills"] is False
    settings.save_profile("Hero", g.p)
    assert settings.load_profile("Hero")["use_teleport_skills"] == was
    assert file_choices() == MINE
    for undo in reversed(r.undo):
        undo()
    back()
    assert g.p["use_teleport_skills"] == was


def test_a_value_set_twice_for_now_comes_back_to_the_first_and_is_never_written_meanwhile() -> None:
    p = settings.Saved({"a": 1, "b": 1})
    outer = settings.set_for_now(p, {"a": 2})
    inner = settings.set_for_now(p, {"a": 3, "b": 9})
    assert p.held_back == {"a": 1, "b": 1}
    inner()
    assert p["a"] == 2 and p.held_back == {"a": 1}      # the outer one still holds the first value
    outer()
    assert (p["a"], p["b"], p.held_back, p.active) == (1, 1, {}, set())
