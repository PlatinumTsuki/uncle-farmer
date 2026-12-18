"""A name copied as "name@server" in the Team tab (who may join, who gets the team) counts on that
server only, the way it does in the private messages list (trust.py); it never matched anyone."""

from __future__ import annotations

from typing import Any

from conftest import as_bot

from test_team_handover import HandGame, bot as hand_bot
from test_team_requests import Bot, Game
from unclefarmer import settings
from unclefarmer.engine import teamlead

S1 = settings.character_profile("Hero", 1234, "S1")
OLD = settings.character_profile("Hero", 1234)         # a profile key that names no server


def listed(game: Game, *entries: Any, key: str | None = S1) -> Bot:
    b = Bot(game, team_accept_who="list", team_accept_list=list(entries))
    if key is not None:
        b.profile_key = key                                   # type: ignore[attr-defined]
    return b


def test_a_name_with_this_characters_server_is_let_in() -> None:
    game = Game([("Bob", 555), ("Carol", 31)])
    b = listed(game, "Bob@S1", "31@S1")
    assert sorted(teamlead.take_requests(as_bot(b))) == ["Bob", "Carol"]


def test_a_name_with_another_server_is_not_let_in() -> None:
    game = Game([("Bob", 555), ("Carol", 31)])
    b = listed(game, "Bob@S2", "31@S2")
    assert teamlead.take_requests(as_bot(b)) == []


def test_the_server_is_matched_whatever_the_case() -> None:
    game = Game([("Bob", 555)])
    assert teamlead.take_requests(as_bot(listed(game, "bob@s1"))) == ["Bob"]


def test_an_entry_without_a_server_counts_on_every_server() -> None:
    game = Game([("Bob", 555)])
    assert teamlead.take_requests(as_bot(listed(game, "Bob", key=OLD))) == ["Bob"]


def test_a_server_entry_for_a_character_whose_server_is_unknown_does_not_count() -> None:
    game = Game([("Bob", 555)])
    assert teamlead.take_requests(as_bot(listed(game, "Bob@S1", key=OLD))) == []
    game = Game([("Bob", 555)])
    assert teamlead.take_requests(as_bot(listed(game, "Bob@S1", key=None))) == []     # (a stand-in with no key at all)


def test_the_team_goes_to_the_first_listed_player_of_this_server() -> None:
    game = HandGame({"Bob": (555, True), "Carol": (31, True)})
    b = hand_bot(game, ["Bob@S2", "carol@s1"])
    b.profile_key = S1                                        # type: ignore[attr-defined]
    assert teamlead.hand_over(as_bot(b)) == "Carol"
    assert game.heir == "Carol"


def test_nobody_of_another_server_gets_the_team() -> None:
    game = HandGame({"Bob": (555, True)})
    b = hand_bot(game, ["Bob@S2", "555@S2"])
    b.profile_key = S1                                        # type: ignore[attr-defined]
    assert teamlead.hand_over(as_bot(b)) is None
    assert game.leader is True
