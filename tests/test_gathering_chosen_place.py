"""Gathering outside at a place the player chose in "Place": one the game refuses is given up for the rest
of the run (it used to be tried again and again, the player's own places passing every refusal)."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import as_bot, stand_in

from test_gathering import Game, market as market, own  # noqa: F401  (a fixture)
from unclefarmer.engine import gathering
from unclefarmer.engine.bot import Stopped

MOST_TRIES = 6


def refusing_game(monkeypatch: pytest.MonkeyPatch) -> tuple[Game, list[Any]]:
    """A game that never lets anyone gather, and every place gather_here is asked about (an endless
    retry ends the test with Stopped instead of hanging it)."""
    g = Game(map_id=1041, vitality=4, catches_on=False)
    monkeypatch.setattr(gathering.beasts, "off", stand_in(gathering.beasts.off, lambda b: None))
    asked: list[Any] = []
    real = gathering.gather_here

    def counted(b: Any, cfg: dict[str, Any], skill: str, p: dict[str, Any], end_at: float | None) -> str:
        asked.append(p["label"])
        if len(asked) > MOST_TRIES:
            raise Stopped("tried again and again")
        return real(b, cfg, skill, p, end_at)
    monkeypatch.setattr(gathering, "gather_here", counted)
    return g, asked


def test_a_chosen_place_the_game_refuses_is_not_tried_again(market: None, monkeypatch: pytest.MonkeyPatch) -> None:
    g, asked = refusing_game(monkeypatch)
    cfg = dict(gathering.DEFAULTS, gang=False, known_places=False, place="north bank",
               places=[own(name="north bank")])
    notes = gathering.run(as_bot(g), cfg)
    assert asked == ["north bank"]
    assert cfg["refused"][gathering.place_key(own())] == 3 and g.saved          # remembered, as ever
    assert any("none of the outside places we tried" in n for n in notes)


def test_after_a_refused_chosen_place_another_one_is_used(market: None, monkeypatch: pytest.MonkeyPatch) -> None:
    g, asked = refusing_game(monkeypatch)
    other = own(x=15, y=397, name="south shore")
    cfg = dict(gathering.DEFAULTS, gang=False, known_places=False, place="north bank",
               places=[own(name="north bank"), other])
    gathering.run(as_bot(g), cfg)
    assert asked == ["north bank", "south shore"]                                # each tried once, then none left


def test_the_chosen_place_is_tried_again_in_the_next_run(market: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """The refusal is kept in the profile, but the player's own place still gets its try at the next start."""
    g, asked = refusing_game(monkeypatch)
    cfg = dict(gathering.DEFAULTS, gang=False, known_places=False, place="north bank",
               places=[own(name="north bank")])
    gathering.run(as_bot(g), cfg)
    gathering.run(as_bot(g), cfg)
    assert asked == ["north bank", "north bank"]


def test_a_place_that_takes_us_is_gathered_at_as_before(market: None, monkeypatch: pytest.MonkeyPatch) -> None:
    g, asked = refusing_game(monkeypatch)
    g.catches_on = True
    cfg = dict(gathering.DEFAULTS, gang=False, known_places=False, place="north bank",
               places=[own(name="north bank")])
    notes = gathering.run(as_bot(g), cfg)
    assert asked == ["north bank"] and "gathered at north bank" in notes and not cfg["refused"]
