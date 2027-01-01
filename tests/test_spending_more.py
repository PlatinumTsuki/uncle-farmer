"""More cases of the spending tools: a price that is too high, the menu wait of the character,
two pieces of one name, a price page missed once."""

from __future__ import annotations

from typing import Any

import pytest

from spending_world import World, real_bot
from test_spending_repro import SPARE, WORN, piece, walk_to
from unclefarmer import jsonio
from unclefarmer.engine import bagrules, crafting, market, potionmaker as pm
from unclefarmer.engine.botparts import dialogs


def test_message_when_the_exact_item_is_only_too_dear(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    w = World({"Arnebia": 0}, {101: [{"id": 500, "name": "Pet Small Red Potion", "qty": 50, "price": 9000},
                                     {"id": 499, "name": "Small Red Potion", "qty": 5, "price": 12000}]})
    monkeypatch.setattr(market, "folder", lambda: str(tmp_path))
    b, lines = real_bot(w)
    walk_to(monkeypatch, w, b)
    market.run(b, "buy", {"names": ["Small Red Potion"], "count": 5, "max_price": 10000})
    assert w.market.bought == []
    assert any("no lot named exactly" in s and "10000 gold coins or less" in s for s in lines), lines


def enhance(monkeypatch: pytest.MonkeyPatch, gear: list[dict[str, Any]], agent: int = 86,
            **profile: Any) -> tuple[World, Any, list[str]]:
    w = World({"Arnebia": 10 ** 6, "Level 5 Equipment Enhance Crystal": 20})
    w.gear = gear
    b, lines = real_bot(w, **profile)
    b.agent_version = agent
    walk_to(monkeypatch, w, b)
    crafting.enhance(b, {"items": ["Sniper Belt"], "where": "city", "up_to": 6, "make_crystals": False,
                         "protect": "never", "max_fails": 1})
    return w, b, lines


def test_the_menu_wait_of_the_character_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    w = World({"Arnebia": 10 ** 6, "Level 5 Equipment Enhance Crystal": 20})
    w.gear = [piece(SPARE, "Sniper Belt", 5, 0)]
    b, _lines = real_bot(w, menu_keys_retry=True)
    walk_to(monkeypatch, w, b)
    slept = b.sleep
    events: list[str] = []

    def sleep(seconds: float) -> None:
        if seconds == dialogs.MENU_WAIT:
            events.append("wait")
        slept(seconds)

    choose = w.choose

    def choosing(r: int, c: int, sig: int) -> str:
        events.append("choose:%s" % (w.screen[0] if w.screen else None))
        return choose(r, c, sig)

    b.sleep = sleep
    w.choose = choosing
    crafting.enhance(b, {"items": ["Sniper Belt"], "where": "city", "up_to": 6, "make_crystals": False,
                         "protect": "never"}, True)
    i = events.index("choose:forge_list")
    assert events[i - 1] == "wait", events


def test_two_worn_of_one_name_none_is_touched_and_it_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    w, _b, lines = enhance(monkeypatch, [piece(SPARE, "Sniper Belt", 5, 1), piece(WORN, "Sniper Belt", 5, 1)])
    assert w.forged == [] and w.screen is None
    assert any("take it off first" in s for s in lines), lines


def test_two_in_the_bag_that_differ_none_is_touched_and_it_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    w, _b, lines = enhance(monkeypatch, [piece(SPARE, "Sniper Belt", 5, 0),
                                         dict(piece(WORN, "Sniper Belt", 4, 0), o=3)])       # another quality
    assert w.forged == []
    assert any("pieces are named" in s for s in lines), lines


def test_a_worn_piece_the_game_refuses_is_said_and_spends_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    w = World({"Arnebia": 10 ** 6, "Level 5 Equipment Enhance Crystal": 20})
    w.gear = [piece(SPARE, "Sniper Belt", 5, 0)]
    b, lines = real_bot(w)
    walk_to(monkeypatch, w, b)
    real = b.a.json

    def worn_after_the_read(line: str) -> Any:
        answer = real(line)
        if line == "mem equipment":
            w.gear[0]["equipped"] = 1          # put on since it was read: the Forger lists it all the same
        return answer

    monkeypatch.setattr(b.a, "json", worn_after_the_read)
    crafting.enhance(b, {"items": ["Sniper Belt"], "where": "city", "up_to": 6, "make_crystals": False,
                         "protect": "never"})
    assert w.forged == [] and w.bag["Arnebia"] == 10 ** 6 and w.bag["Level 5 Equipment Enhance Crystal"] == 20
    assert any("take it off first" in s for s in lines), lines


def test_a_page_missed_once_with_materials_in_the_bag(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    r = pm.BY_NAME["small red potion"]
    w = World({"Arnebia": 10 ** 6, **r.needs})
    w.maxload = 100000
    jsonio.save(str(tmp_path / "item_weights.json"), {})
    monkeypatch.setattr(bagrules, "WEIGHTS", str(tmp_path / "item_weights.json"))
    monkeypatch.setattr(market, "folder", lambda: str(tmp_path))
    real = pm.read_page
    calls: list[str] = []

    def once_missed(b: Any, where: str, name: str) -> Any:
        calls.append(name)
        if len(calls) == 1:
            b.close_dialogs()
            return None
        return real(b, where, name)

    monkeypatch.setattr(pm, "read_page", once_missed)
    b, lines = real_bot(w)
    walk_to(monkeypatch, w, b)
    pm.run(b, pm.config({"potion_maker": {"targets": {"Small Red Potion": r.makes}, "supply": "none"}}))
    assert w.made == ["Small Red Potion"], lines
