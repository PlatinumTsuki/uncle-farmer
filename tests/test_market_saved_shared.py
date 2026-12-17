# pyright: reportPrivateUsage=false
"""Market searcher and buyer: My list and the sellers (saved.json) are one file for every market window.
A window opened earlier never puts back what another window took off, or takes off what it added."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("wx")

from test_market_window import _host  # noqa: E402

from unclefarmer.engine import market  # noqa: E402
from unclefarmer.gui import market as window  # noqa: E402


@pytest.fixture
def made(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[], Any]]:
    import wx
    monkeypatch.setattr(market, "folder", lambda: str(tmp_path))
    app = wx.GetApp() or wx.App(False)
    host = _host()

    def quiet(*_a: object, **_k: object) -> None:
        return None
    monkeypatch.setattr(window, "info", quiet)
    monkeypatch.setattr(window, "error", quiet)
    frames: list[Any] = []

    def make() -> Any:
        w = window.MarketFrame(host, 0, "someone")      # type: ignore[arg-type]
        frames.append(w)
        return w
    yield make
    for w in frames:
        w.Destroy()
    host.Destroy()
    del app


def names() -> list[str]:
    return [str(i["name"]) for i in market.read_file(market.SAVED_FILE)["items"]]


def test_an_item_taken_off_in_one_window_is_not_put_back_by_another(made: Callable[[], Any]) -> None:
    market.write_file(market.SAVED_FILE, {"items": [{"name": "Stone"}, {"name": "Herb"}], "sellers": []})
    first, second = made(), made()
    second.items.Select(0)
    second.forget()                                             # Stone off, in the second window
    assert names() == ["Herb"]
    first.custom.SetValue("Lesser Blood")
    first.remember()                                            # the first still held both when it opened
    assert names() == ["Lesser Blood", "Herb"]
    assert [i["name"] for i in first.saved["items"]] == ["Lesser Blood", "Herb"]


def test_an_item_added_in_one_window_is_not_lost_when_another_takes_one_off(made: Callable[[], Any]) -> None:
    market.write_file(market.SAVED_FILE, {"items": [{"name": "Stone"}, {"name": "Herb"}], "sellers": []})
    first, second = made(), made()
    first.custom.SetValue("Lesser Blood")
    first.remember()
    second.items.Select(0)                                      # the second never saw Lesser Blood
    second.forget()
    assert names() == ["Lesser Blood", "Herb"]
    assert second.items.GetItemCount() == 2                     # and now shows it


def search_seller(w: Any, ids: str) -> None:
    w.kind.SetSelection(window.KINDS.index("seller"))
    w.sync_kind()
    w.seller_ids.SetValue(ids)
    w.host.runs.clear()                                         # the stand-in host keeps the job it was given
    w.start_search()


def test_a_search_adds_its_item_and_sellers_to_what_another_window_holds(made: Callable[[], Any]) -> None:
    market.write_file(market.SAVED_FILE, {"items": [{"name": "Stone"}], "sellers": [{"id": 222, "note": ""}]})
    first, second = made(), made()
    second.items.Select(0)
    second.forget()                                             # Stone off in the second window
    search_seller(second, "333")
    first.custom.SetValue("Herb")
    first.start_search()                                        # By item: Herb is remembered
    search_seller(first, "111")
    saved = market.read_file(market.SAVED_FILE)
    assert [i["name"] for i in saved["items"]] == ["Herb"]
    assert [x["id"] for x in saved["sellers"]] == [111, 333, 222]


def test_a_missing_or_broken_file_does_not_empty_the_list_a_window_holds(made: Callable[[], Any]) -> None:
    market.write_file(market.SAVED_FILE, {"items": [{"name": "Stone"}], "sellers": []})
    w = made()
    Path(market.folder(), market.SAVED_FILE).write_text("{not json", encoding="utf-8")
    w.custom.SetValue("Herb")
    w.remember()
    assert names() == ["Herb", "Stone"]


def test_searching_my_whole_list_uses_the_list_as_the_file_holds_it_now(made: Callable[[], Any]) -> None:
    market.write_file(market.SAVED_FILE, {"items": [{"name": "Stone", "max": 5}], "sellers": []})
    first, second = made(), made()
    second.custom.SetValue("Herb")
    second.remember()
    first.host.runs.clear()
    first.start_list_search()
    request = market.read_file(market.job_file(market.REQUEST_FILE, 0))
    assert sorted(request["limits"]) == ["Herb", "Stone"]
