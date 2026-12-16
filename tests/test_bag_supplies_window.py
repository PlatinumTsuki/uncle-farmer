"""The bag window's Supplies page: what is saved, what a copy counts as already there, one line an item,
and what Add an item says."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest

from unclefarmer import settings, speech

wx = pytest.importorskip("wx")

WHO = "Hero"
POTION = "Large Red Potion"


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    window = wx.Frame(None)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


def _record_speech(into: list[str]) -> Callable[..., None]:
    def speak(text: str, interrupt: bool = False) -> None:
        into.append(text)
    return speak


def _ignore_code(_code: int) -> None:
    return None


def _profile(**kw: Any) -> None:
    p = settings.load_profile(WHO)
    p.update(kw)
    settings.save_profile(WHO, p)


def _open(frame: Any, monkeypatch: pytest.MonkeyPatch, who: str = WHO) -> Any:
    from unclefarmer.gui import bagmanager
    d = bagmanager.BagManagerDialog(frame, who, settings.load_profile(who))
    monkeypatch.setattr(d, "EndModal", _ignore_code)
    return d


def _save(d: Any) -> None:
    d.on_ok(wx.CommandEvent())


def _typed(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    from unclefarmer.gui import bagmanager

    class Entry:
        def __init__(self, *_a: Any) -> None: ...

        def ShowModal(self) -> int:
            return wx.ID_OK

        def GetValue(self) -> str:
            return text

        def Destroy(self) -> None: ...

    monkeypatch.setattr(bagmanager.wx, "TextEntryDialog", Entry)


def _saved() -> list[dict[str, Any]]:
    return settings.load_profile(WHO)["restock"]


def _with_a_potion_on_a_hotkey() -> None:
    _profile(scan={"hotkeys": [{"item": POTION}], "bag": [{"name": POTION, "count": 5}]})


# ------------------------------------------------------------------ an unticked "just tell me" line
def test_an_unticked_tell_line_the_player_made_is_kept(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    d = _open(frame, monkeypatch)
    try:
        d.supplies.append({"item": "Wolf Fur", "min": 4, "stock": 40, "source": "tell", "on": False})
        _save(d)
    finally:
        d.Destroy()
    assert [(r["item"], r["min"], r["stock"], r["on"]) for r in _saved()] == [("Wolf Fur", 4, 40, False)]
    d = _open(frame, monkeypatch)
    try:
        assert [r["item"] for r in d.supplies] == ["Wolf Fur"]
        assert not d.supply_list.IsChecked(0)
    finally:
        d.Destroy()


def test_a_line_added_then_unticked_is_not_erased(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    d = _open(frame, monkeypatch)
    try:
        _typed(monkeypatch, "Wolf Fur")
        d.add_supply()
        d.supply_list.Check(0, False)
        d.set_supply(checked=0)
        _save(d)
    finally:
        d.Destroy()
    assert [(r["item"], r["on"]) for r in _saved()] == [("Wolf Fur", False)]


def test_a_suggestion_nobody_touched_is_still_not_saved(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_a_potion_on_a_hotkey()
    d = _open(frame, monkeypatch)
    try:
        assert [r["item"] for r in d.supplies] == [POTION] and not d.supply_list.IsChecked(0)
        _save(d)
    finally:
        d.Destroy()
    assert _saved() == []


def test_a_suggestion_that_was_changed_or_ticked_is_saved_even_unticked_or_tell(frame: Any,
                                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    _with_a_potion_on_a_hotkey()
    d = _open(frame, monkeypatch)
    try:
        d.supply_list.SetSelection(0)
        d.on_supply()
        d.low.SetValue(12)
        _save(d)                                 # unticked, only its numbers changed
    finally:
        d.Destroy()
    assert [(r["item"], r["min"], r["on"]) for r in _saved()] == [(POTION, 12, False)]


def test_a_tell_line_ticked_then_unticked_back_to_the_offer_is_a_suggestion_again(frame: Any,
                                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    _with_a_potion_on_a_hotkey()
    d = _open(frame, monkeypatch)
    try:
        d.supply_list.Check(0, True)
        d.set_supply(checked=0)
        d.supply_list.Check(0, False)
        d.set_supply(checked=0)
        _save(d)
    finally:
        d.Destroy()
    assert _saved() == []


def test_an_unticked_line_does_not_buy_and_does_not_tell(frame: Any) -> None:
    from conftest import as_bot
    from test_town import TownBot
    from unclefarmer.engine import town
    b = TownBot(bag=[{"name": "Wolf Fur", "count": 0}])
    rules = [{"item": "Wolf Fur", "min": 4, "stock": 40, "source": "tell", "on": False}]
    assert town.needs(as_bot(b), rules) == [] and town.restock(as_bot(b), rules) is False
    assert b.spoken == []


# ------------------------------------------------------------------ a copy of the Supplies
THEIRS = {"restock": [{"item": POTION, "min": 20, "stock": 90, "source": "both", "on": True},
                      {"item": "Wolf Fur", "min": 4, "stock": 40, "source": "storage", "on": True}]}


def test_a_copy_does_not_count_a_suggestion_as_already_there(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_a_potion_on_a_hotkey()
    d = _open(frame, monkeypatch)
    try:
        lines = d.copy_parts(THEIRS, ["supplies"], replace=False)
        assert lines == ["Supplies: 2 put in, 0 already there"]
        got = {r["item"]: r for r in d.supplies}
        assert got[POTION]["on"] is True and got[POTION]["stock"] == 90 and len(d.supplies) == 2
        _save(d)
    finally:
        d.Destroy()
    assert {r["item"]: r["stock"] for r in _saved()} == {POTION: 90, "Wolf Fur": 40}


def test_a_copy_keeps_a_suggestion_it_does_not_replace(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_a_potion_on_a_hotkey()
    d = _open(frame, monkeypatch)
    try:
        d.copy_parts({"restock": [THEIRS["restock"][1]]}, ["supplies"], replace=False)
        assert sorted(r["item"] for r in d.supplies) == sorted([POTION, "Wolf Fur"])
        assert not d.supply_list.IsChecked([r["item"] for r in d.supplies].index(POTION))
        _save(d)
    finally:
        d.Destroy()
    assert [r["item"] for r in _saved()] == ["Wolf Fur"]                # the suggestion is still only a suggestion


def test_a_copy_still_counts_a_line_the_player_chose(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _profile(restock=[{"item": POTION, "min": 5, "stock": 50, "source": "buy", "on": False}])
    d = _open(frame, monkeypatch)
    try:
        lines = d.copy_parts(THEIRS, ["supplies"], replace=False)
        assert lines == ["Supplies: 1 put in, 1 already there"]
        assert [r["stock"] for r in d.supplies if r["item"] == POTION] == [50]     # its own numbers kept
    finally:
        d.Destroy()


def test_replacing_the_supplies_makes_them_theirs_and_keeps_other_suggestions(frame: Any,
                                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    _with_a_potion_on_a_hotkey()
    d = _open(frame, monkeypatch)
    try:
        d.copy_parts({"restock": [THEIRS["restock"][1]]}, ["supplies"], replace=True)
        assert sorted(r["item"] for r in d.supplies) == sorted([POTION, "Wolf Fur"])
        _save(d)
    finally:
        d.Destroy()
    assert [r["item"] for r in _saved()] == ["Wolf Fur"]


def test_a_copy_from_a_character_without_supplies_changes_nothing(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_a_potion_on_a_hotkey()
    d = _open(frame, monkeypatch)
    try:
        assert d.copy_parts({}, ["supplies"], replace=False) == ["Supplies: 0 put in, 0 already there"]
        assert [r["item"] for r in d.supplies] == [POTION]
    finally:
        d.Destroy()


def test_two_lines_of_one_item_in_their_supplies_come_in_once(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    d = _open(frame, monkeypatch)
    try:
        twice = {"restock": [THEIRS["restock"][1], dict(THEIRS["restock"][1], stock=99)]}
        assert d.copy_parts(twice, ["supplies"], replace=False) == ["Supplies: 1 put in, 1 already there"]
        assert [r["stock"] for r in d.supplies] == [40]
    finally:
        d.Destroy()


# ------------------------------------------------------------------ one line an item
def test_adding_a_supply_already_in_the_list_selects_it_instead_of_a_second_line(frame: Any,
                                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    _profile(restock=[{"item": POTION, "min": 5, "stock": 50, "source": "buy", "on": False}])
    spoken: list[str] = []
    monkeypatch.setattr(speech, "speak", _record_speech(spoken))
    d = _open(frame, monkeypatch)
    try:
        _typed(monkeypatch, " large red potion ")
        d.add_supply()
        assert len(d.supplies) == 1 and d.supplies[0]["stock"] == 50 and d.supplies[0]["on"] is True
        assert d.supply_list.GetSelection() == 0 and d.supply_list.IsChecked(0)
        assert spoken == ["%s is already in the list" % POTION]
        _typed(monkeypatch, "Wolf Fur")
        d.add_supply()
        assert [r["item"] for r in d.supplies] == [POTION, "Wolf Fur"]
    finally:
        d.Destroy()


def test_adding_a_suggested_item_by_name_uses_the_suggestion(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_a_potion_on_a_hotkey()
    d = _open(frame, monkeypatch)
    try:
        _typed(monkeypatch, POTION)
        d.add_supply()
        assert len(d.supplies) == 1 and d.supplies[0]["on"] is True
        _save(d)
    finally:
        d.Destroy()
    assert [(r["item"], r["on"]) for r in _saved()] == [(POTION, True)]


# ------------------------------------------------------------------ Add an item
def test_an_added_item_is_kept_after_a_save_and_a_reopening_and_is_said(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    spoken: list[str] = []
    monkeypatch.setattr(speech, "speak", _record_speech(spoken))
    d = _open(frame, monkeypatch)
    try:
        _typed(monkeypatch, "Wolf Fur")
        d.add_item()
        assert spoken == ["Wolf Fur added to Keep"]
        _save(d)
    finally:
        d.Destroy()
    d = _open(frame, monkeypatch)
    try:
        assert "Wolf Fur".lower() in [n.lower() for n in d.item_lists.members("keep")]
    finally:
        d.Destroy()
    assert settings.load_profile(WHO)["bag_rules"]["wolf fur"]["action"] == "keep"


def test_an_added_name_already_sorted_says_where_it_is(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _profile(bag_rules={"wolf fur": {"action": "sell", "keep": 2}})
    spoken: list[str] = []
    monkeypatch.setattr(speech, "speak", _record_speech(spoken))
    d = _open(frame, monkeypatch)
    try:
        _typed(monkeypatch, "Wolf Fur")
        d.add_item()
        assert spoken == ["Wolf Fur added to Sell"]
        _save(d)
    finally:
        d.Destroy()
    assert settings.load_profile(WHO)["bag_rules"] == {"wolf fur": {"action": "sell", "keep": 2}}


def test_a_shard_added_by_name_says_it_went_to_the_shards_page(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    spoken: list[str] = []
    monkeypatch.setattr(speech, "speak", _record_speech(spoken))
    d = _open(frame, monkeypatch)
    try:
        _typed(monkeypatch, "Wolf Shard")
        d.add_item()
        assert spoken == ["Wolf Shard added to Keep on the Shards page"]
        assert "wolf shard" in [n.lower() for n in d.shard_lists.members("keep")]
        _save(d)
    finally:
        d.Destroy()
    assert settings.load_profile(WHO)["bag_rules"]["wolf shard"]["action"] == "keep"
