# pyright: reportPrivateUsage=false
"""The Equipment Enhancer takes the Forger's own row of a piece in the bag, by its uid.

The Forger lists worn pieces and pieces in the bag side by side, in no order, and answers "The
equipment you are wearing cannot be enhanced" to a worn one. So only a piece with equipped == 0
(`mem equipment`: 1 worn, 0 in the bag, -1 broken) is ever taken, and pieces that can't be told
apart are never guessed.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, as_bot, stand_in
from test_crafting import Bot, menu

from unclefarmer.engine import crafting

OFFER_PAGE = ("forging Wildfire Armor;common , Enhancement level increased from 0 to 1, requires 1 Level 1 "
              "Equipment Enhance Crystal, costs 100 arnebia | 50.0% success rate")
REFUSAL = "The equipment you are wearing cannot be enhanced"


def piece(uid: int, state: int, *, quality: int = 1, level: int = 0, name: str = "Wildfire Armor") -> dict[str, Any]:
    return {"uid": uid, "name": name, "equipped": state, "quality": quality, "enhanced": level}


def forger_row(uid: int, text: str) -> dict[str, Any]:
    return {"flags": 8, "options": [text], "cmd": [2, uid, 0, 0]}


class Forger:
    """A Forger whose list shows the rows given (worn and bag pieces mixed), and what is chosen."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, gear: list[dict[str, Any]], listed: list[int],
                 page: str = OFFER_PAGE, said: list[str] | None = None) -> None:
        rows = [[forger_row(uid, "Great  Wildfire Armor;perfect | enhancement level: 9" if uid < 100
                            else " Wildfire Armor;common | enhancement level: 0")] for uid in listed]
        self.bot = Bot(bag=[{"name": "Arnebia", "count": 100000}], top=menu(["enhance equipment"], *rows))
        self.rows = rows
        self.bot.gear = gear
        clock = Clock()
        self.bot.clock = clock

        def sleep(seconds: float) -> None:
            self.bot.sleeps.append(seconds)
            clock.advance(seconds)

        self.bot.sleep = sleep
        self.chosen: list[int] = []
        spoken = list(said or [])
        link = self.bot.a
        plain = link.json
        link.json = lambda line: {"ok": True, "said": [{"text": t} for t in spoken], "now": 0} \
            if line.startswith("said") else plain(line)

        def choose_piece(b: Any, uid: int) -> bool:
            self.chosen.append(uid)
            return True


        def open_craftsman(b: Any, role: str, where: str) -> str:
            self.bot.top, self.bot.open = menu(["enhance equipment"], *self.rows), True     # the Forger's menu again
            return "gang"

        monkeypatch.setattr(crafting, "open_craftsman", stand_in(crafting.open_craftsman, open_craftsman))
        monkeypatch.setattr(crafting, "_choose_piece", stand_in(crafting._choose_piece, choose_piece))
        monkeypatch.setattr(crafting, "menu_text", stand_in(crafting.menu_text, lambda b: page))

    def run(self, item: str = "Wildfire Armor") -> list[str]:
        crafting.enhance(as_bot(self.bot), {"items": [item], "where": "gang", "up_to": 12, "make_crystals": False},
                         check_only=True)
        return self.bot.lines


def test_the_piece_in_the_bag_is_taken_not_the_worn_one_of_the_same_name(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(7, 1, quality=3, level=9), piece(120, 0)], listed=[7, 120])
    lines = forger.run()
    assert forger.chosen == [120]
    assert any("Wildfire Armor: +0 to +1" in line for line in lines)


def test_a_worn_piece_alone_is_not_taken_and_the_player_is_told_to_take_it_off(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(7, 1, quality=3, level=9)], listed=[7])
    lines = forger.run()
    assert forger.chosen == []
    assert any("take it off first" in line for line in lines)


def test_a_broken_piece_is_never_taken(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(10, -1), piece(120, 0)], listed=[10, 120])
    forger.run()
    assert forger.chosen == [120]


def test_a_broken_piece_alone_is_not_taken(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(10, -1)], listed=[10])
    lines = forger.run()
    assert forger.chosen == []
    assert any("nothing was touched" in line for line in lines)


def test_identical_pieces_in_the_bag_take_the_first_one_the_forger_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    gear = [piece(120, 0), piece(121, 0), piece(7, 1, quality=3, level=9)]
    forger = Forger(monkeypatch, gear, listed=[7, 121, 120])
    forger.run()
    assert forger.chosen == [120]
    unlisted = Forger(monkeypatch, gear, listed=[7, 121])
    unlisted.run()
    assert unlisted.chosen == [121]


def test_pieces_in_the_bag_that_differ_are_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    for gear in ([piece(120, 0, level=4), piece(121, 0, quality=2)], [piece(120, 0), piece(121, 0, quality=2)],
                 [dict(piece(120, 0), type=1), dict(piece(121, 0, level=4), type=2)]):
        forger = Forger(monkeypatch, gear, listed=[120, 121])
        lines = forger.run()
        assert forger.chosen == []
        assert any("2 pieces are named Wildfire Armor" in line for line in lines)


def test_pieces_that_differ_by_their_level_alone_take_the_most_advanced_first(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """A run stopped half-way leaves twins at different levels. The one enhanced is bound by it; the other
    isn't: binding sets them no further apart."""
    gear = [dict(piece(120, 0, level=3), n=0), dict(piece(121, 0, level=5), n=1), dict(piece(122, 0, level=4), n=1)]
    forger = Forger(monkeypatch, gear, listed=[120, 121, 122])
    forger.run()
    assert forger.chosen == [121]
    unlisted = Forger(monkeypatch, gear, listed=[120, 122])
    unlisted.run()
    assert unlisted.chosen == [122]                    # the next most advanced the Forger lists


def test_pieces_whose_quality_or_level_is_unknown_are_not_taken_for_alike(monkeypatch: pytest.MonkeyPatch) -> None:
    bare = [{"uid": 120, "name": "Wildfire Armor", "equipped": 0}, {"uid": 121, "name": "Wildfire Armor", "equipped": 0}]
    forger = Forger(monkeypatch, bare, listed=[120, 121])
    forger.run()
    assert forger.chosen == []


def test_a_piece_whose_place_is_unknown_is_not_taken(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [{"uid": 120, "name": "Wildfire Armor", "quality": 1, "enhanced": 0}], listed=[120])
    forger.run()
    assert forger.chosen == []


def test_a_bag_piece_the_forger_does_not_list_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(120, 0)], listed=[7])
    lines = forger.run()
    assert forger.chosen == []
    assert any("didn't list Wildfire Armor" in line for line in lines)


def test_the_games_refusal_of_a_worn_piece_is_said_and_that_piece_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(120, 0), piece(121, 0)], listed=[120], page=REFUSAL)
    lines = forger.run()
    assert any("take it off first" in line for line in lines)
    assert not any("didn't say which crystal" in line for line in lines)
    assert forger.bot.clock is not None and forger.bot.clock.time() - 1000.0 < crafting.OFFER_WAIT


def test_the_games_refusal_said_aloud_is_heard_too(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(120, 0)], listed=[120], page="enhance equipment", said=[REFUSAL])
    lines = forger.run()
    assert any("take it off first" in line for line in lines)
    assert not any("didn't say which crystal" in line for line in lines)


def test_the_refusal_stops_only_that_piece(monkeypatch: pytest.MonkeyPatch) -> None:
    gear = [piece(120, 0), piece(121, 0, name="Wildfire Belt")]
    forger = Forger(monkeypatch, gear, listed=[120, 121], page=REFUSAL)
    crafting.enhance(as_bot(forger.bot), {"items": ["Wildfire Armor", "Wildfire Belt"], "where": "gang", "up_to": 12,
                                          "make_crystals": False}, check_only=True)
    assert forger.chosen == [120, 121]
    assert sum("take it off first" in line for line in forger.bot.lines) == 2


def test_the_row_is_found_by_uid_not_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(7, 1, quality=3, level=9), piece(120, 0)], listed=[7, 120])
    assert crafting._item_row(as_bot(forger.bot), 120)[1] == 0
    assert crafting._item_row(as_bot(forger.bot), 7)[1] == 9
    assert crafting._item_row(as_bot(forger.bot), 8) == (None, None)


def _two_armors() -> Bot:
    bot = Bot(top=menu([forger_row(7, "Great  Wildfire Armor;perfect | enhancement level: 9")],
                       [forger_row(120, " Wildfire Armor;common | enhancement level: 0")]))
    bot.open = True
    return bot


def test_the_piece_is_chosen_at_its_own_row(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = _two_armors()
    at: list[tuple[int, int]] = []
    monkeypatch.setattr(crafting.menus, "choose_at",
                        stand_in(crafting.menus.choose_at, lambda b, top, row, col: at.append((row, col)) or True))
    assert crafting._choose_piece(as_bot(bot), 120)
    assert at == [(1, 0)]


def test_without_a_direct_choice_the_piece_is_chosen_by_its_whole_row_text(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = _two_armors()
    monkeypatch.setattr(crafting.menus, "choose_at", stand_in(crafting.menus.choose_at, lambda b, top, row, col: False))
    assert crafting._choose_piece(as_bot(bot), 120)
    assert bot.top is not None and bot.top["row"] == 1


def test_rows_that_read_the_same_are_not_guessed(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = Bot(top=menu([forger_row(120, " Wildfire Armor;common | enhancement level: 0")],
                       [forger_row(121, " Wildfire Armor;common | enhancement level: 0")]))
    bot.open = True
    monkeypatch.setattr(crafting.menus, "choose_at", stand_in(crafting.menus.choose_at, lambda b, top, row, col: False))
    assert not crafting._choose_piece(as_bot(bot), 121)
    assert bot.chooses == []


def test_a_name_ticked_twice_is_enhanced_once(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(120, 0)], listed=[120])
    crafting.enhance(as_bot(forger.bot), {"items": ["Wildfire Armor", " wildfire  armor"], "where": "gang", "up_to": 12,
                                          "make_crystals": False}, check_only=True)
    assert forger.chosen == [120]


def _answering(forger: Forger, said: list[dict[str, Any]], chat: list[dict[str, Any]]) -> list[str]:
    """The agent's `said` and `chat` as it answers them: only what is newer than the mark asked for."""
    plain = forger.bot.a.json
    asked: list[str] = []

    def answer(line: str) -> Any:
        asked.append(line)
        verb, _space, rest = line.partition(" ")
        if verb == "said":
            return {"ok": True, "now": 1000, "said": [r for r in said if r["t"] > int(rest)]}
        if verb == "chat":
            return {"ok": True, "last": 5, "chat": [r for r in chat if r["n"] > int(rest)]}
        return plain(line)

    forger.bot.a.json = answer
    return asked


def test_the_refusal_in_the_chat_is_heard(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(120, 0)], listed=[120], page="enhance equipment")
    _answering(forger, [], [{"n": 6, "channel": 0, "name": "", "text": REFUSAL}])
    assert any("take it off first" in line for line in forger.run())


def test_a_player_saying_the_refusal_in_the_chat_is_not_the_game(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(120, 0)], listed=[120], page="enhance equipment")
    _answering(forger, [], [{"n": 6, "channel": 3, "name": "Bob", "text": REFUSAL}])
    lines = forger.run()
    assert not any("take it off first" in line for line in lines)
    assert any("didn't say which crystal" in line for line in lines)


def test_a_refusal_from_before_the_choice_is_not_this_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(120, 0)], listed=[120], page="enhance equipment")
    _answering(forger, [{"t": 400, "text": REFUSAL}], [{"n": 3, "channel": 0, "name": "", "text": REFUSAL}])
    lines = forger.run()
    assert not any("take it off first" in line for line in lines)


@pytest.mark.parametrize("items", ["Wildfire Armor", None, 7, [None, 3, ["Wildfire Armor"]]])
def test_a_hand_edited_list_of_pieces_asks_the_forger_for_nothing(monkeypatch: pytest.MonkeyPatch, items: Any) -> None:
    forger = Forger(monkeypatch, [piece(120, 0)], listed=[120])
    crafting.enhance(as_bot(forger.bot), {"items": items, "where": "gang", "up_to": 12, "make_crystals": False},
                     check_only=True)
    assert forger.chosen == []
    assert forger.bot.lines == []             # not one letter of a text asked for as if it were a piece


# ---------------------------------------------------------------- pieces of one name that differ, and the goal
def test_the_piece_below_the_goal_is_the_one_meant_when_another_has_reached_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """A +12 and a +3 in the bag, the goal +12: the +12 has nothing left to do, the +3 is enhanced."""
    forger = Forger(monkeypatch, [piece(120, 0, level=12), piece(121, 0, level=3)], listed=[120, 121])
    lines = forger.run()
    assert forger.chosen == [121]
    assert not any("which one to enhance" in line for line in lines)


def test_pieces_that_have_reached_the_goal_are_set_aside_before_telling_alike_ones(
        monkeypatch: pytest.MonkeyPatch) -> None:
    gear = [piece(120, 0, level=12), piece(121, 0, level=3), piece(122, 0, level=3)]
    forger = Forger(monkeypatch, gear, listed=[120, 122, 121])
    forger.run()
    assert forger.chosen == [121]                      # one of the two alike +3, not the +12
    unlisted = Forger(monkeypatch, gear, listed=[120, 122])
    unlisted.run()
    assert unlisted.chosen == [122]                    # the one the Forger does list


def test_several_pieces_below_the_goal_that_differ_are_left_alone_and_it_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(120, 0, level=12), piece(121, 0, level=3), piece(122, 0, level=5, quality=2)],
                    listed=[120, 121, 122])
    lines = forger.run()
    assert forger.chosen == []
    assert any("2 pieces are named Wildfire Armor" in line for line in lines)      # the two below, not the three


def test_pieces_that_differ_and_all_reached_the_goal_have_nothing_to_do(monkeypatch: pytest.MonkeyPatch) -> None:
    forger = Forger(monkeypatch, [piece(120, 0, level=12), piece(121, 0, quality=2, level=12)], listed=[120, 121])
    for row in forger.rows:
        row[0]["options"] = [" Wildfire Armor;perfect | enhancement level: 12"]
    lines = forger.run()
    assert forger.chosen == []
    assert any("+12: done" in line for line in lines)
    assert not any("which one to enhance" in line for line in lines)


def test_a_piece_whose_level_is_unknown_is_not_set_aside(monkeypatch: pytest.MonkeyPatch) -> None:
    bare = {"uid": 121, "name": "Wildfire Armor", "equipped": 0, "quality": 1}
    forger = Forger(monkeypatch, [piece(120, 0, level=12), bare], listed=[120, 121])
    lines = forger.run()
    assert forger.chosen == []
    assert any("pieces are named" in line or "which one to enhance" in line for line in lines)


def test_without_a_goal_pieces_that_differ_are_still_left_alone() -> None:
    """The window asks without a goal: what differs stays marked as not told apart."""
    from test_crafting import Bot as GameBot
    bot = GameBot(bag=[])
    bot.gear = [piece(120, 0, level=12), piece(121, 0, level=3)]
    assert crafting._piece_uids(as_bot(bot), "Wildfire Armor") is None
    assert crafting._piece_uids(as_bot(bot), "Wildfire Armor", 12) == [121]


@pytest.mark.parametrize("bare", [{"uid": 120, "name": "Wildfire Armor", "equipped": 0, "enhanced": 2},
                                  {"uid": 120, "name": "Wildfire Armor", "equipped": 0, "quality": 1},
                                  {"uid": 120, "name": "Wildfire Armor", "equipped": 0}])
def test_a_single_piece_in_the_bag_is_taken_even_when_its_quality_or_level_is_unknown(
        monkeypatch: pytest.MonkeyPatch, bare: dict[str, Any]) -> None:
    forger = Forger(monkeypatch, [bare], listed=[120])
    lines = forger.run()
    assert forger.chosen == [120]
    assert not any("which one to enhance" in line for line in lines)


def test_two_pieces_with_an_unknown_quality_or_level_are_still_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    pair = [{"uid": 120, "name": "Wildfire Armor", "equipped": 0, "enhanced": 2},
            {"uid": 121, "name": "Wildfire Armor", "equipped": 0, "enhanced": 2}]
    forger = Forger(monkeypatch, pair, listed=[120, 121])
    lines = forger.run()
    assert forger.chosen == []
    assert any("which one to enhance" in line for line in lines)
