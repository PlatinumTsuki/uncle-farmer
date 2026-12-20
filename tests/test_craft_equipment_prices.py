"""Tools, Craft equipment, the window: a price typed for a material counts without a press of "Set that
price", and starting to buy with a material left without a price asks first, naming it."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import settings
from unclefarmer.engine import craftgear as cg

wx = pytest.importorskip("wx")

LINE = {"level": 30, "class": "Warrior", "piece": "fighter's Courage", "quality": "normal", "count": 2, "id": 84040}


@pytest.fixture
def frame(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    monkeypatch.setattr(cg, "LEARNED", str(tmp_path / "_learned_craft_recipes.json"))
    cg.reset_catalogue()
    app = wx.GetApp() or wx.App(False)
    try:
        window = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


def _dialog(frame: Any, **cfg: Any) -> Any:
    from unclefarmer.gui.craftgear import CraftGearDialog
    p = settings.load_profile("Hero")
    p["scan"] = {"class": "Warrior", "level": 72}
    p["craft_equipment"] = dict({"lines": [dict(LINE)]}, **cfg)
    settings.save_profile("Hero", p)
    d = CraftGearDialog(frame, "Hero")
    d.codes = []                                  # type: ignore[attr-defined]
    d.EndModal = d.codes.append                   # type: ignore[attr-defined,method-assign]
    return d


def _asked(monkeypatch: pytest.MonkeyPatch, answer: int) -> list[str]:
    shown: list[str] = []

    def box(text: str, *_a: object, **_k: object) -> int:
        shown.append(text)
        return answer
    monkeypatch.setattr(wx, "MessageBox", box)
    return shown


def test_a_typed_price_is_kept_without_pressing_set_that_price(frame: Any) -> None:
    d = _dialog(frame, buy=True)
    try:
        mats = [d.material.GetString(i) for i in range(d.material.GetCount())]
        assert mats
        d.material.SetSelection(0)
        d.show_price()
        d.price.SetValue(1234)                    # typed, "Set that price" never pressed
        d.done(wx.ID_OK)
    finally:
        d.Destroy()
    assert settings.load_profile("Hero")["craft_equipment"]["prices"] == {mats[0]: 1234}


def test_a_typed_price_shows_in_the_prices_kept_and_a_typed_zero_takes_no_limit_off(frame: Any) -> None:
    d = _dialog(frame)
    try:
        first = d.material.GetString(0)
        d.price.SetValue(50)
        assert d.settings_now()["prices"] == {first: 50}
        assert d.price_list.GetCount() == 1
        d.price.SetValue(0)                       # only "Set that price" removes a limit
        assert d.settings_now()["prices"] == {first: 50}
        d.on_price(wx.CommandEvent())
        assert d.settings_now()["prices"] == {}
        assert d.price_list.GetCount() == 0
    finally:
        d.Destroy()


def test_another_materials_price_is_not_touched_by_a_typed_one(frame: Any) -> None:
    d = _dialog(frame)
    try:
        assert d.material.GetCount() >= 2
        second = d.material.GetString(1)
        d.prices[second] = 77
        d.price.SetValue(10)
        got = d.settings_now()["prices"]
        assert got[second] == 77 and got[d.material.GetString(0)] == 10
    finally:
        d.Destroy()


def test_starting_with_a_material_left_without_a_price_asks_and_names_it(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.crafting import START
    shown = _asked(monkeypatch, wx.NO)
    d = _dialog(frame, buy=True)
    try:
        first, second = d.material.GetString(0), d.material.GetString(1)
        d.prices[first] = 40                      # one price set, the others not
        d.show_price()
        d.done(START)
    finally:
        d.Destroy()
    assert d.codes == [] and len(shown) == 1       # type: ignore[attr-defined]
    assert second in shown[0] and first not in shown[0]


def test_starting_asks_nothing_when_every_material_has_a_price_or_nothing_is_bought(frame: Any,
                                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.crafting import START
    shown = _asked(monkeypatch, wx.NO)
    d = _dialog(frame, buy=True)
    try:
        for i in range(d.material.GetCount()):
            d.prices[d.material.GetString(i)] = 5
        d.show_price()
        d.done(START)
    finally:
        d.Destroy()
    assert d.codes == [START] and shown == []     # type: ignore[attr-defined]
    d = _dialog(frame, buy=False)
    try:
        d.done(START)
    finally:
        d.Destroy()
    assert d.codes == [START] and shown == []     # type: ignore[attr-defined]


def test_check_only_never_asks(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.crafting import CHECK
    shown = _asked(monkeypatch, wx.NO)
    d = _dialog(frame, buy=True)
    try:
        d.done(CHECK)
    finally:
        d.Destroy()
    assert d.codes == [CHECK] and shown == []     # type: ignore[attr-defined]


def test_a_price_typed_for_a_material_stays_with_it_when_another_material_is_chosen(frame: Any) -> None:
    d = _dialog(frame)
    try:
        first, second = d.material.GetString(0), d.material.GetString(1)
        d.price.SetValue(300)                     # typed for the first material, "Set that price" never pressed
        d.material.SetSelection(1)
        d.on_material()
        assert d.price.GetValue() == 0            # the box shows the second material's own price
        d.material.SetSelection(0)
        d.on_material()
        assert d.price.GetValue() == 300
        assert d.settings_now()["prices"] == {first: 300} and second not in d.settings_now()["prices"]
    finally:
        d.Destroy()


def test_a_price_typed_and_not_set_is_not_lost_when_the_list_of_pieces_changes_the_materials(frame: Any) -> None:
    d = _dialog(frame)
    try:
        first = d.material.GetString(0)
        d.price.SetValue(70)
        d.fill_materials()                        # the list of materials is rebuilt
        assert d.prices == {first: 70} and d.price.GetValue() == 70
    finally:
        d.Destroy()


def test_choosing_another_material_with_nothing_typed_changes_no_price(frame: Any) -> None:
    d = _dialog(frame)
    try:
        second = d.material.GetString(1)
        d.prices[second] = 9
        d.material.SetSelection(1)
        d.on_material()
        d.material.SetSelection(0)
        d.on_material()
        assert d.prices == {second: 9}
    finally:
        d.Destroy()


def test_starting_asks_only_about_materials_the_bag_lacks(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.crafting import START
    shown = _asked(monkeypatch, wx.NO)
    d = _dialog(frame, buy=True)
    try:
        first = d.material.GetString(0)
        d.bag = {first: 10 ** 6}                  # type: ignore[attr-defined]  (the last scan: plenty of the first)
        _start_names = d.materials_to_buy()
        assert first not in _start_names and len(_start_names) == d.material.GetCount() - 1
        d.done(START)
        assert len(shown) == 1 and first not in shown[0]
        d.bag = {m: 10 ** 6 for m in d.materials()}
        shown.clear()
        d.done(START)
        assert shown == [] and d.codes == [START]  # type: ignore[attr-defined]
    finally:
        d.Destroy()


def test_a_line_of_as_many_as_it_can_always_lacks_its_materials(frame: Any) -> None:
    d = _dialog(frame, lines=[dict(LINE, count=0)])
    try:
        d.bag = {m: 10 ** 6 for m in d.materials()}  # type: ignore[attr-defined]
        assert d.materials_to_buy() == d.materials()
    finally:
        d.Destroy()
