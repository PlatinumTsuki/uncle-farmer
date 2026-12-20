"""What a gathering run says it did: where it gathered, and why no place was chosen."""

from __future__ import annotations

from typing import Any

import pytest

from conftest import as_bot, stand_in
from test_gathering import Game, buyer, market as market, own  # noqa: F401  (a fixture)
from unclefarmer.engine import gathering


def _quiet_beasts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gathering.beasts, "off", stand_in(gathering.beasts.off, lambda b: None))


def _cfg(sell: bool = False, **over: Any) -> dict[str, Any]:
    return dict(gathering.DEFAULTS, gang=False, known_places=False, sell=sell,
                **dict(dict(places=[own(name="north bank")]), **over))


def test_a_full_bag_still_says_where_it_gathered(monkeypatch: pytest.MonkeyPatch) -> None:
    _quiet_beasts(monkeypatch)
    g = Game(map_id=1041, vitality=20)
    monkeypatch.setattr(g, "refresh_sheet",
                        lambda force=False: {"level": 85, "age": 0, "maxload": 10000,
                                             "load": 10000 if len(g.casts) >= 2 else 100,
                                             "vitality": float(g.vitality)})
    notes = gathering.run(as_bot(g), _cfg())
    assert len(g.casts) >= 2
    assert notes == ["gathered at north bank", "the bag is full"]


def test_a_cast_and_the_stop_in_the_same_look_still_say_where_it_gathered(monkeypatch: pytest.MonkeyPatch) -> None:
    _quiet_beasts(monkeypatch)
    g = Game(map_id=1041, vitality=41)
    notes = gathering.run(as_bot(g), _cfg(stop_vitality=40))
    assert len(g.casts) == 1
    assert notes == ["gathered at north bank", "stopped with 40.0 Vitality left, as you set"]


def test_a_place_is_said_once_however_many_times_it_is_come_back_to(
        market: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _quiet_beasts(monkeypatch)
    g = Game(map_id=1041, vitality=8)
    buyer(g, [("Milkfish", 670)])

    def sheet(force: bool = False) -> dict[str, Any]:
        full = g.bag.get("Milkfish", 0) >= 6                     # until the catch is sold
        return {"level": 85, "age": 0, "maxload": 10000, "load": 10000 if full else 100,
                "vitality": float(g.vitality)}
    monkeypatch.setattr(g, "refresh_sheet", sheet)
    notes = gathering.run(as_bot(g), _cfg(sell=True))
    assert len(g.travelled) >= 2 and notes.count("gathered at north bank") == 1


def test_an_unreadable_level_is_not_a_missing_place(monkeypatch: pytest.MonkeyPatch) -> None:
    g = Game(map_id=1041)
    monkeypatch.setattr(g, "refresh_sheet", lambda force=False: None)
    monkeypatch.setattr(g, "me", lambda: dict(Game.me(g), sheet=None))
    cfg = dict(gathering.DEFAULTS, gang=False, sell=False)
    notes = gathering.run(as_bot(g), cfg)
    assert g.starts == 0 and not g.travelled
    text = " ".join(notes)
    assert "level" in text and "add it in" not in text
    checked = gathering.run(as_bot(g), cfg, check_only=True)
    assert "add one where you stand" not in " ".join(checked)
    assert any("level" in n and "outside" in n for n in checked)


def test_a_known_level_with_no_place_still_says_to_add_one(monkeypatch: pytest.MonkeyPatch) -> None:
    g = Game(map_id=1041)
    cfg = dict(gathering.DEFAULTS, gang=False, sell=False, known_places=False, places=[], outside=True)
    notes = gathering.run(as_bot(g), cfg)
    assert any("add it in" in n for n in notes)
    assert "add one where you stand" in " ".join(gathering.run(as_bot(g), cfg, check_only=True))


def test_a_named_place_the_way_to_fails_is_said_and_no_other_place_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine.bot import Stopped
    _quiet_beasts(monkeypatch)
    g = Game(map_id=1041)
    real_travel = g.travel

    def travel(mid: int, cell: tuple[float, float] | None = None) -> None:
        if cell == (15, 397):
            raise Stopped("no way there")
        real_travel(mid, cell)
    monkeypatch.setattr(g, "travel", travel)
    cfg = _cfg(place="south shore", places=[own(x=15, y=397, name="south shore"), own(name="north bank")])
    notes = gathering.run(as_bot(g), cfg)
    assert g.starts == 0 and g.travelled == []
    assert notes == ["couldn't get to the place you chose - not gathering anywhere else"]


def test_a_busy_spot_does_not_pass_for_our_own_casts_when_our_id_was_not_known_at_first(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Other players fishing at the spot cast the same skill: their casts are none of ours to count."""
    _quiet_beasts(monkeypatch)
    g = Game(map_id=1041, catches_on=False)
    real_me = g.me
    looks = {"n": 0}

    def me() -> dict[str, Any]:
        looks["n"] += 1
        return dict(real_me(), id=None) if looks["n"] == 1 else real_me()      # (the first look: no id yet)
    monkeypatch.setattr(g, "me", me)
    real_sleep = g.sleep

    def sleep(seconds: float) -> None:
        g.casts.append({"t": g.ms() + 1, "caster": 999, "seq": len(g.casts), "skill": "Fishing"})
        real_sleep(seconds)
    monkeypatch.setattr(g, "sleep", sleep)
    why = gathering.gather_here(as_bot(g), _cfg(), "Fishing", dict(own(), label="north bank"), g.clock.time() + 600)
    assert why == "refused" and getattr(g, "gather_casts", 0) == 0


def _spoken(g: Game) -> list[str]:
    spoken: list[str] = []

    def log(line: str, speak: bool = False) -> None:
        g.lines.append(line)
        if speak:
            spoken.append(line)
    g.log = log  # type: ignore[method-assign]
    return spoken


def test_a_named_place_the_way_to_fails_once_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine.bot import Stopped
    _quiet_beasts(monkeypatch)
    g = Game(map_id=1041)
    real_travel = g.travel
    tries: list[int] = []

    def travel(mid: int, cell: tuple[float, float] | None = None) -> None:
        if cell == (15, 397):
            tries.append(1)
            if len(tries) == 1:
                raise Stopped("no way there")
        real_travel(mid, cell)
    monkeypatch.setattr(g, "travel", travel)
    spoken = _spoken(g)
    cfg = _cfg(place="south shore", places=[own(x=15, y=397, name="south shore"), own(name="north bank")])
    notes = gathering.run(as_bot(g), cfg)
    assert len(tries) == 2 and g.starts >= 1
    assert "couldn't get to the place you chose - not gathering anywhere else" not in notes
    assert any("couldn't get to south shore" in line for line in spoken)


def test_a_named_place_the_way_to_fails_twice_stops_after_two_tries(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine.bot import Stopped
    _quiet_beasts(monkeypatch)
    g = Game(map_id=1041)
    tries: list[int] = []

    def travel(mid: int, cell: tuple[float, float] | None = None) -> None:
        tries.append(1)
        raise Stopped("no way there")
    monkeypatch.setattr(g, "travel", travel)
    spoken = _spoken(g)
    cfg = _cfg(place="south shore", places=[own(x=15, y=397, name="south shore"), own(name="north bank")])
    notes = gathering.run(as_bot(g), cfg)
    assert len(tries) == 2 and g.starts == 0
    assert notes == ["couldn't get to the place you chose - not gathering anywhere else"]
    assert "couldn't get to the place you chose - not gathering anywhere else" in spoken


def test_an_unnamed_place_the_way_to_fails_is_left_after_one_try(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine.bot import Stopped
    _quiet_beasts(monkeypatch)
    g = Game(map_id=1041)
    real_travel = g.travel
    tries: list[tuple[float, float] | None] = []

    def travel(mid: int, cell: tuple[float, float] | None = None) -> None:
        if cell == (15, 397):
            tries.append(cell)
            raise Stopped("no way there")
        real_travel(mid, cell)
    monkeypatch.setattr(g, "travel", travel)
    cfg = _cfg(places=[own(x=15, y=397, name="south shore")])
    gathering.run(as_bot(g), cfg)
    assert len(tries) == 1 and g.starts == 0


def test_a_named_place_missing_from_the_list_is_said_once_when_another_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    _quiet_beasts(monkeypatch)
    g = Game(map_id=1041)
    spoken = _spoken(g)
    cfg = _cfg(place="old pier", places=[own(name="north bank")])
    gathering.run(as_bot(g), cfg)
    said = [line for line in spoken if "isn't in the list" in line]
    assert said == ["the place you chose isn't in the list - gathering at north bank instead"]
    assert g.starts >= 1
