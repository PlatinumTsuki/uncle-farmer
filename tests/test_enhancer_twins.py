# pyright: reportPrivateUsage=false
"""Pieces of one name that are the same in quality and level: the Equipment Enhancer does them one
after the other, each by its own uid, and never a piece the player did not ask for. Through the real
tool and the real Bot (spending_world.py)."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import pytest

from spending_world import World, real_bot
from test_spending_repro import SPARE, WORN, piece, walk_to
from unclefarmer import jsonio, paths
from unclefarmer.engine import crafting
from unclefarmer.engine.bot import Bot, Stopped

pytest.importorskip("wx")

from unclefarmer.gui import crafting as gui_crafting  # noqa: E402

A, B, C, RING = SPARE, 333, 444, 555
CRYSTAL = "Level 5 Equipment Enhance Crystal"
NEXT = "another Sniper Belt in the bag is below +6: it is next"


def belt(uid: int, level: int, worn: int = 0, quality: int = 4, name: str = "Sniper Belt") -> dict[str, Any]:
    return dict(piece(uid, name, level, worn), o=quality)


def pack(*gear: dict[str, Any], crystals: int = 20, arnebia: int = 10 ** 6) -> World:
    w = World({"Arnebia": arnebia, CRYSTAL: crystals})
    w.gear = list(gear)
    return w


def bot_at_the_forger(monkeypatch: pytest.MonkeyPatch, w: World) -> tuple[Bot, list[str]]:
    b, lines = real_bot(w)
    walk_to(monkeypatch, w, b)
    return b, lines


def enhance(b: Bot, items: tuple[str, ...] = ("Sniper Belt",), max_fails: int = 1, check_only: bool = False,
            up_to: int = 6) -> None:
    crafting.enhance(b, {"items": list(items), "where": "city", "up_to": up_to, "make_crystals": False,
                         "protect": "never", "max_fails": max_fails}, check_only=check_only)


def levels(w: World) -> dict[int, int]:
    return {g["uid"]: g["p"] for g in w.gear}


def after_each_forge(monkeypatch: pytest.MonkeyPatch, w: World, then: Callable[[int], None]) -> None:
    real = w._forge

    def forge(uid: int) -> None:
        real(uid)
        then(uid)

    monkeypatch.setattr(w, "_forge", forge)


def equipment_answers(monkeypatch: pytest.MonkeyPatch, b: Bot, answer: Callable[[int, Any], Any]) -> None:
    """`mem equipment` as answer(how many times it was asked, the true list) gives it."""
    real = b.a.json
    asked = [0]

    def json(line: str) -> Any:
        if line != "mem equipment":
            return real(line)
        asked[0] += 1
        return answer(asked[0], real(line))

    monkeypatch.setattr(b.a, "json", json)


def test_pieces_that_are_alike_are_enhanced_one_after_the_other(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(WORN, 4, worn=1), belt(B, 4), belt(C, 4), belt(RING, 5, name="Iron Ring"))
    b, lines = bot_at_the_forger(monkeypatch, w)
    enhance(b, ("Sniper Belt", "Iron Ring"))
    assert w.forged == [A, A, B, B, C, C, RING], lines                   # then the next name, as before
    assert levels(w) == {A: 6, WORN: 4, B: 6, C: 6, RING: 6}             # the worn one is never taken
    assert lines.count(NEXT) == 2
    assert sum("Sniper Belt is +6: done" in s for s in lines) == 3


def test_a_finished_piece_is_set_aside_and_each_alike_one_below_is_done(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 6), belt(B, 4), belt(C, 4))
    b, lines = bot_at_the_forger(monkeypatch, w)
    enhance(b)
    assert w.forged == [B, B, C, C], lines
    assert sum("is +6: done" in s for s in lines) == 2 and lines.count(NEXT) == 1


def test_the_list_and_the_job_say_the_same_of_pieces_that_differ(monkeypatch: pytest.MonkeyPatch) -> None:
    """One at the goal beside two alike below it: the list's label allows for both to be done."""
    scan = {"bag_gear": [{"name": "Sniper Belt", "quality": 4, "enhanced": level} for level in (6, 3, 3)]}
    label = gui_crafting.bag_candidates(scan)[0]["Sniper Belt"]
    assert "the ones below your goal are enhanced only if they are all the same" in label
    w = pack(belt(A, 6), belt(B, 3), belt(C, 3))
    b, lines = bot_at_the_forger(monkeypatch, w)
    enhance(b)
    assert levels(w) == {A: 6, B: 6, C: 6}, lines


# ------------------------------------------------------------ a run stopped before the goal
def character(monkeypatch: pytest.MonkeyPatch, w: World, who: str = "Hero") -> tuple[Bot, list[str]]:
    """A run of that character: what it takes up is remembered under its name."""
    b, lines = bot_at_the_forger(monkeypatch, w)
    b.profile_key = who
    return b, lines


def run_stopped_after(monkeypatch: pytest.MonkeyPatch, w: World, forges: int,
                      items: tuple[str, ...] = ("Sniper Belt",)) -> None:
    """A run the player stops once the Forger has forged that many times in all."""
    b, _lines = character(monkeypatch, w)
    after_each_forge(monkeypatch, w, lambda uid: b.stop_event.set() if len(w.forged) == forges else None)
    with pytest.raises(Stopped):
        enhance(b, items)


def kept(who: str = "Hero") -> dict[str, Any]:
    """What the profiles folder remembers of that character's stopped runs."""
    rows = jsonio.read(os.path.join(paths.PROFILES, crafting.FORGING), {})
    return rows.get(who, {})


def of(*uids: int, up_to: int = 6) -> dict[str, Any]:
    return {"sniper belt": {"up_to": up_to, "uids": list(uids)}}


def test_after_a_stop_half_way_the_most_advanced_piece_goes_first(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4), belt(C, 4))
    run_stopped_after(monkeypatch, w, 3)
    assert levels(w) == {A: 6, B: 5, C: 4} and kept() == of(A, B, C)
    again, lines = character(monkeypatch, w)                             # the next run: B is ahead of C
    enhance(again)
    assert w.forged == [A, A, B, B, C, C], lines
    assert levels(w) == {A: 6, B: 6, C: 6}
    assert lines.count(NEXT) == 1 and kept() == {}


def test_the_most_advanced_one_goes_first_whatever_order_the_game_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 2), belt(B, 2), belt(C, 2))
    run_stopped_after(monkeypatch, w, 1)
    w.gear[1]["p"] = 5                                                   # (B taken further by hand)
    b, lines = character(monkeypatch, w)
    enhance(b)
    assert w.forged == [A, B, A, A, A, C, C, C, C], lines


def test_a_spare_of_the_name_is_not_forged_by_the_run_that_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 2))
    run_stopped_after(monkeypatch, w, 2)
    w.gear.append(belt(C, 0))                                            # a spare got since
    b, lines = character(monkeypatch, w)
    enhance(b)
    assert levels(w) == {A: 6, C: 0} and w.forged == [A] * 4, lines
    assert kept() == {}


def test_a_spare_alike_to_one_of_the_stopped_run_is_not_part_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4))
    run_stopped_after(monkeypatch, w, 1)
    w.gear.append(belt(C, 4))
    b, lines = character(monkeypatch, w)
    enhance(b)
    assert levels(w) == {A: 6, B: 6, C: 4} and w.forged == [A, A, B, B], lines


def test_pieces_given_up_after_their_failures_are_gone_on_with(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4))
    w.fail = True
    b, _lines = character(monkeypatch, w)
    enhance(b)
    assert w.forged == [A] and kept() == of(A, B)
    w.fail = False
    again, lines = character(monkeypatch, w)                             # B is now the more advanced
    enhance(again)
    assert w.forged == [A, B, B, A, A, A] and levels(w) == {A: 6, B: 6}, lines


def test_the_worn_pieces_of_a_stopped_run_are_waited_for(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4))
    run_stopped_after(monkeypatch, w, 1)
    w.gear[0]["equipped"] = 1
    w.gear.append(belt(C, 4))
    b, lines = character(monkeypatch, w)
    enhance(b)
    assert w.forged == [A] and any("take it off first" in s for s in lines), lines
    assert kept() == of(A)
    w.gear[0]["equipped"] = 0
    again, lines = character(monkeypatch, w)
    enhance(again)
    assert levels(w) == {A: 6, C: 4}, lines


def test_a_worn_piece_stays_part_of_the_run_while_the_others_are_forged(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4))
    run_stopped_after(monkeypatch, w, 1)
    w.gear[1]["equipped"] = 1
    b, lines = character(monkeypatch, w)
    enhance(b)
    assert levels(w) == {A: 6, B: 4} and sorted(kept()["sniper belt"]["uids"]) == sorted([A, B]), lines
    w.gear[1]["equipped"] = 0
    w.gear.append(belt(C, 2))
    again, lines = character(monkeypatch, w)
    enhance(again)
    assert levels(w) == {A: 6, B: 6, C: 2} and kept() == {}, lines


def test_another_goal_forgets_the_stopped_run(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4))
    run_stopped_after(monkeypatch, w, 1)
    w.gear.append(belt(C, 4))
    b, lines = character(monkeypatch, w)
    enhance(b, up_to=7)
    assert w.forged == [A] and any("which one to enhance can't be told" in s for s in lines), lines
    assert kept() == {}


def test_a_name_no_longer_ticked_is_forgotten(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(RING, 4, name="Iron Ring"))
    run_stopped_after(monkeypatch, w, 1)
    b, _lines = character(monkeypatch, w)
    enhance(b, ("Iron Ring",))
    assert kept() == {}
    w.gear.append(belt(C, 4))
    again, lines = character(monkeypatch, w)
    enhance(again)
    assert levels(w)[A] == 5 and any("which one to enhance can't be told" in s for s in lines), lines


def test_check_only_looks_at_the_stopped_run_and_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 2), belt(B, 2))
    run_stopped_after(monkeypatch, w, 1)
    b, lines = character(monkeypatch, w)
    enhance(b, check_only=True)
    assert any("+3 to +4 needs" in s for s in lines), lines
    enhance(b, up_to=7, check_only=True)
    enhance(b, ("Iron Ring",), check_only=True)
    assert w.forged == [A] and kept() == of(A, B)


def test_each_character_keeps_its_own_stopped_run(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4))
    run_stopped_after(monkeypatch, w, 1)
    w.gear.append(belt(C, 4))
    other, lines = character(monkeypatch, w, "Bob")
    enhance(other)
    assert w.forged == [A] and any("which one to enhance can't be told" in s for s in lines), lines
    assert kept() == of(A) and kept("Bob") == {}


def test_a_run_that_forged_nothing_is_not_remembered(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4), arnebia=0)
    b, lines = character(monkeypatch, w)
    enhance(b)
    assert w.forged == [] and any("not enough spare arnebia" in s for s in lines)
    assert kept() == {}


def test_pieces_gone_from_the_bag_leave_the_usual_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4))
    run_stopped_after(monkeypatch, w, 1)
    w.gear[:] = [belt(C, 4)]                                             # A was sold or stored
    b, lines = character(monkeypatch, w)
    enhance(b)
    assert levels(w) == {C: 6} and kept() == {}, lines


def test_a_memory_file_that_is_broken_or_held_does_not_stop_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    os.makedirs(paths.PROFILES, exist_ok=True)
    with open(os.path.join(paths.PROFILES, crafting.FORGING), "w", encoding="utf-8") as f:
        f.write("{broken")
    w = pack(belt(A, 4))
    run_stopped_after(monkeypatch, w, 1)
    assert kept() == of(A)

    def held(*_args: Any, **_kw: Any) -> None:
        raise PermissionError("held by another program")

    monkeypatch.setattr(jsonio, "save", held)
    b, lines = character(monkeypatch, w)
    enhance(b)
    assert levels(w) == {A: 6}, lines


def test_a_run_with_no_character_remembers_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4))
    b, _lines = bot_at_the_forger(monkeypatch, w)
    enhance(b)
    assert levels(w) == {A: 6} and not os.path.exists(os.path.join(paths.PROFILES, crafting.FORGING))


@pytest.mark.parametrize("marks", [{}, {"o": 3}, {"r": 4_000_000_000_000}])
def test_pieces_at_different_levels_no_run_took_up_are_left_alone(
        monkeypatch: pytest.MonkeyPatch, marks: dict[str, Any]) -> None:
    w = pack(belt(A, 3), dict(belt(B, 5), **marks))
    b, lines = character(monkeypatch, w)
    enhance(b)
    assert w.forged == [] and any("which one to enhance can't be told" in s for s in lines), lines


@pytest.mark.parametrize("gear", [[belt(A, 6), belt(B, 6)], [belt(A, 6), belt(B, 6, quality=3)]])
def test_pieces_all_at_the_goal_are_said_done_once(monkeypatch: pytest.MonkeyPatch,
                                                   gear: list[dict[str, Any]]) -> None:
    w = pack(*(dict(g) for g in gear))
    b, lines = bot_at_the_forger(monkeypatch, w)
    enhance(b)
    assert w.forged == []
    assert sum("is +6: done" in s for s in lines) == 1 and NEXT not in lines


def test_the_second_piece_is_left_when_the_arnebia_runs_out(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4), arnebia=200)                        # a try costs 100
    b, lines = bot_at_the_forger(monkeypatch, w)
    enhance(b)
    assert w.forged == [A, A] and levels(w) == {A: 6, B: 4}
    assert any("not enough spare arnebia" in s for s in lines)


def test_the_second_piece_is_left_when_the_crystals_run_out(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4), crystals=2)
    b, lines = bot_at_the_forger(monkeypatch, w)
    enhance(b)
    assert w.forged == [A, A] and levels(w) == {A: 6, B: 4}
    assert any("out of Level 5 Equipment Enhance Crystals" in s for s in lines)


def test_a_stop_in_the_second_piece_is_carried_on_by_the_next_run(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4))
    b, _lines = bot_at_the_forger(monkeypatch, w)
    after_each_forge(monkeypatch, w, lambda uid: b.stop_event.set() if len(w.forged) == 3 else None)
    with pytest.raises(Stopped):
        enhance(b)
    assert levels(w) == {A: 6, B: 5}
    again, _more = bot_at_the_forger(monkeypatch, w)                     # the next run: A is at the goal
    enhance(again)
    assert w.forged == [A, A, B, B] and levels(w) == {A: 6, B: 6}


def test_a_piece_given_up_after_its_failures_leaves_its_twin_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4))
    w.fail = True
    b, lines = bot_at_the_forger(monkeypatch, w)
    enhance(b)
    assert w.forged == [A] and levels(w)[B] == 4                         # only a piece at the goal moves on
    assert any("1 failures in a row - stopping Sniper Belt" in s for s in lines)


def test_a_piece_that_comes_to_the_bag_during_the_job_is_not_touched(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4))
    b, lines = bot_at_the_forger(monkeypatch, w)
    after_each_forge(monkeypatch, w, lambda uid: w.gear.append(belt(C, 4)) if len(w.forged) == 1 else None)
    enhance(b)
    assert w.forged == [A, A, B, B] and levels(w)[C] == 4, lines


def test_a_twin_put_on_during_the_job_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4))
    b, lines = bot_at_the_forger(monkeypatch, w)
    after_each_forge(monkeypatch, w, lambda uid: w.gear[1].update(equipped=1))
    enhance(b)
    assert w.forged == [A, A] and levels(w)[B] == 4, lines
    assert NEXT not in lines


def test_an_equipment_list_that_cannot_be_read_later_leaves_the_forger_to_judge(
        monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4))
    b, lines = bot_at_the_forger(monkeypatch, w)
    equipment_answers(monkeypatch, b, lambda n, true: true if n == 1 else {"error": "busy: the game"})
    enhance(b)
    assert w.forged == [A, A, B, B], lines


def test_a_stale_equipment_list_does_not_bring_a_finished_piece_back(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4))
    b, lines = bot_at_the_forger(monkeypatch, w)
    old = [dict(g) for g in w.gear]
    equipment_answers(monkeypatch, b, lambda n, true: [dict(g) for g in old])
    enhance(b)
    assert w.forged == [A, A, B, B], lines
    assert lines.count(NEXT) == 1


def test_the_failures_in_a_row_are_counted_for_each_piece(monkeypatch: pytest.MonkeyPatch) -> None:
    """A's success shows late in the Forger's list, so it is counted as a failure; B still has both
    of its own tries."""
    w = pack(belt(A, 5), belt(B, 5))
    b, lines = bot_at_the_forger(monkeypatch, w)
    late: list[int] = []                        # the listings left before A's success shows

    def then(uid: int) -> None:
        if uid == A:
            w.gear[0]["p"] -= 1
            late.append(2)
        elif w.forged.count(B) == 1:
            w.gear[1]["p"] -= 2                 # B's first try fails

    after_each_forge(monkeypatch, w, then)
    real = w.choose

    def choose(r: int, c: int, sig: int) -> str:
        if late and w.screen == ("forger",):    # about to list the pieces
            late[0] -= 1
            if not late[0]:
                w.gear[0]["p"] += 1
                late.clear()
        return real(r, c, sig)

    monkeypatch.setattr(w, "choose", choose)
    enhance(b, max_fails=2)
    assert w.forged == [A, B, B, B], lines
    assert levels(w) == {A: 6, B: 6}


def test_check_only_looks_at_one_of_the_pieces_that_are_alike(monkeypatch: pytest.MonkeyPatch) -> None:
    w = pack(belt(A, 4), belt(B, 4))
    b, lines = bot_at_the_forger(monkeypatch, w)
    enhance(b, check_only=True)
    assert w.forged == [] and NEXT not in lines
    assert sum("+4 to +5 needs" in s for s in lines) == 1
