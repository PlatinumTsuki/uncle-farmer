"""Tools, Potion Maker, the window: starting to buy with a material the run needs left without a most
price asks first and names it; a material nothing needs, a price set or another supply asks nothing."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import settings

wx = pytest.importorskip("wx")


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    try:
        window = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


def _dialog(frame: Any, tmp_path: Path, **cfg: Any) -> Any:
    from unclefarmer.gui.potions import PotionMakerDialog
    p = settings.load_profile("Hero")
    p["potion_maker"] = dict({"targets": {"Small Red Potion": 3, "Small Blue Potion": 3}, "supply": "buy"}, **cfg)
    settings.save_profile("Hero", p)
    d = PotionMakerDialog(frame, "Hero")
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


def _start(d: Any) -> None:
    from unclefarmer.gui.crafting import START
    d.done(START)


def test_the_question_names_every_material_the_run_needs_and_has_no_price_for(
        frame: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shown = _asked(monkeypatch, wx.NO)
    d = _dialog(frame, tmp_path)
    try:
        _start(d)
        assert len(shown) == 1 and "Lesser Blood" in shown[0] and "Lesser Pelt" in shown[0]
        assert d.codes == []                      # No: the window stays
    finally:
        d.Destroy()


def test_a_material_with_a_price_is_left_out_of_the_question_even_when_another_has_none(
        frame: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shown = _asked(monkeypatch, wx.NO)
    d = _dialog(frame, tmp_path, prices={"Lesser Blood": 40})
    try:
        _start(d)
        assert len(shown) == 1 and "Lesser Pelt" in shown[0] and "Lesser Blood" not in shown[0]
    finally:
        d.Destroy()


def test_yes_goes_on_and_a_full_set_of_prices_asks_nothing(
        frame: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shown = _asked(monkeypatch, wx.YES)
    d = _dialog(frame, tmp_path)
    try:
        _start(d)
        assert len(shown) == 1 and d.codes                      # Yes: the dialog ends
    finally:
        d.Destroy()
    shown = _asked(monkeypatch, wx.NO)
    d = _dialog(frame, tmp_path, prices={"Lesser Blood": 40, "Lesser Pelt": 50})
    try:
        _start(d)
        assert shown == [] and d.codes
    finally:
        d.Destroy()


def test_nothing_is_asked_when_nothing_is_bought_or_nothing_needs_a_material(
        frame: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shown = _asked(monkeypatch, wx.NO)
    cases: list[dict[str, Any]] = [{"supply": "bag"}, {"supply": "storage"}, {"targets": {}, "fuse_up": "medium"}]
    for cfg in cases:
        d = _dialog(frame, tmp_path, **cfg)
        try:
            _start(d)
        finally:
            d.Destroy()
    assert shown == []


def test_a_material_the_bag_already_holds_enough_of_is_left_out_of_the_question(
        frame: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shown = _asked(monkeypatch, wx.NO)
    d = _dialog(frame, tmp_path)
    try:
        d.bag = {"Lesser Blood": 10 ** 6}         # type: ignore[attr-defined]  (the last scan: more than any plan needs)
        _start(d)
        assert len(shown) == 1 and "Lesser Pelt" in shown[0] and "Lesser Blood" not in shown[0]
        d.bag = {"Lesser Blood": 10 ** 6, "Lesser Pelt": 10 ** 6}
        shown.clear()
        _start(d)
        assert shown == [] and d.codes            # nothing to buy: nothing to ask
    finally:
        d.Destroy()
