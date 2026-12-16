# pyright: reportPrivateUsage=false
"""Market searcher and buyer, the window: Stop ends only a market job, My list can be pruned, the
category a search was limited to is said, and a buy or a check shows what became of each lot."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("wx")

from test_market_window import _host  # noqa: E402

from unclefarmer.engine import market  # noqa: E402
from unclefarmer.engine.market import ListRow, Lot, Search  # noqa: E402
from unclefarmer.gui import market as window  # noqa: E402


def _record_text(into: list[str]) -> Callable[..., None]:
    def say(_w: Any, text: str, *_a: Any) -> None:
        into.append(text)
    return say


@pytest.fixture
def made(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    import wx
    monkeypatch.setattr(market, "folder", lambda: str(tmp_path))
    app = wx.GetApp() or wx.App(False)
    host = _host()
    host.stopped = []                                   # type: ignore[attr-defined]
    host.stop = host.stopped.append                     # type: ignore[attr-defined]
    told: list[str] = []
    monkeypatch.setattr(window, "info", _record_text(told))
    monkeypatch.setattr(window, "error", _record_text(told))
    frames: list[Any] = []

    def make(items: list[dict[str, Any]] | None = None) -> Any:
        market.write_file(market.SAVED_FILE, {"items": items or [], "sellers": []})
        w = window.MarketFrame(host, 0, "someone")      # type: ignore[arg-type]
        frames.append(w)
        w.told = told                                   # type: ignore[attr-defined]
        return w
    yield make, host
    for w in frames:
        w.Destroy()
    host.Destroy()
    del app


# ------------------------------------------------------------------ Stop
def test_stop_ends_the_job_this_window_started(made: Any) -> None:
    make, host = made
    w = make()
    host.runs[0] = SimpleNamespace(kind="errand")
    w.job = "search"
    w.stop_job()
    assert host.stopped == [0]


def test_stop_never_ends_a_farm_or_a_run_it_did_not_start(made: Any) -> None:
    make, host = made
    w = make()
    host.runs[0] = SimpleNamespace(kind="plan")
    w.job = ""
    w.stop_job()
    assert host.stopped == [] and w.told                        # it says why, and stops nothing
    w.job = "search"                                            # a job left over from before
    w.stop_job()
    assert host.stopped == []
    host.runs[0] = SimpleNamespace(kind="errand")               # another errand, none of this window's
    w.job = ""
    w.stop_job()
    assert host.stopped == []


def test_stop_with_nothing_running_does_nothing(made: Any) -> None:
    make, host = made
    w = make()
    w.stop_job()
    assert host.stopped == [] and not w.told


# ------------------------------------------------------------------ My list
def test_an_item_can_be_taken_off_my_list(made: Any) -> None:
    make, _host_ = made
    w = make([{"name": "Lesser Blood", "max": 50}, {"name": "Stone"}, {"name": "Herb"}])
    assert w.selected_category() == window.MY_LIST and w.items.GetItemCount() == 3
    w.items.Select(1)
    w.forget()
    assert [i["name"] for i in w.saved["items"]] == ["Lesser Blood", "Herb"]
    assert [i["name"] for i in market.read_file(market.SAVED_FILE)["items"]] == ["Lesser Blood", "Herb"]
    assert w.items.GetItemCount() == 2 and w.category.GetString(0).startswith("My list (2)")


def test_my_list_can_be_emptied_item_by_item_and_its_search_then_says_it_is_empty(made: Any) -> None:
    make, _host_ = made
    w = make([{"name": "Stone", "max": 5}, {"name": "Herb"}])
    for _i in range(2):
        w.items.Select(0)
        w.forget()
    assert w.saved["items"] == [] and market.read_file(market.SAVED_FILE)["items"] == []
    w.forget()                                                  # nothing selected: nothing happens, and it says so
    assert w.told and w.items.GetItemCount() == 0
    w.start_list_search()
    assert any("empty" in t for t in w.told)


def test_an_item_that_is_not_on_my_list_is_not_touched(made: Any) -> None:
    make, _host_ = made
    w = make([{"name": "Stone"}])
    w.rows = [ListRow(100, "Lesser Blood", lots=2, qty=3, cheapest=5, usual=6)]
    w.category.SetSelection(1)                                  # All items
    w.show_items()
    w.items.Select(0)
    w.forget()
    assert [i["name"] for i in w.saved["items"]] == ["Stone"] and w.told


def test_an_item_is_taken_off_from_all_items_too_by_its_name(made: Any) -> None:
    make, _host_ = made
    w = make([{"name": "lesser blood", "max": 9}])
    w.rows = [ListRow(100, "Lesser Blood", lots=2, qty=3, cheapest=5, usual=6)]
    w.category.SetSelection(1)
    w.show_items()
    w.items.Select(0)
    w.forget()
    assert w.saved["items"] == []


# ------------------------------------------------------------------ the category
def test_a_search_says_the_category_it_was_limited_to() -> None:
    assert Search(names=["Stone"]).describe() == "Stone"
    assert Search(names=["Stone"], cat=100).describe().endswith(" in " + market.category_name(100))
    assert Search(kind="cheapest", names=["Stone"], max_price=5, cat=market.ALL).describe().endswith(
        " in " + market.category_name(market.ALL))
    assert Search(kind="seller", sellers=[7], cat=100).describe().endswith(" in " + market.category_name(100))
    assert Search(kind="seller", sellers=[7]).describe() == "lots of seller 7"


def test_the_status_line_of_a_launched_search_names_the_category(made: Any) -> None:
    make, _host_ = made
    w = make()
    w.rows = [ListRow(100, "Stone", lots=1, qty=1, cheapest=1, usual=1)]
    w.category.SetSelection(2 + [c for c, _n in market.CATEGORIES].index(100))
    w.custom.SetValue("Stone")
    w.start_search()
    assert market.category_name(100) in w.progress.GetValue()


# ------------------------------------------------------------------ what became of each lot
def test_a_check_shows_what_became_of_each_lot(made: Any) -> None:
    make, _host_ = made
    w = make()
    data = {"job": "buy", "state": "done", "started": 1.0, "summary": "checked 2 lots",
            "lines": ["Stone: would buy 2 for 10 gold coins", "Herb: gone (sold or taken back)"],
            "results": [{"id": 1, "name": "Stone", "qty": 2, "outcome": "would buy", "words": "would buy 2 for 10 gold coins"},
                        {"id": 2, "name": "Herb", "qty": 1, "outcome": "gone", "words": "gone (sold or taken back)"}]}
    w.show_status(data)
    assert w.progress.GetValue() == "checked 2 lots"
    assert w.detail.GetValue().splitlines() == ["Stone: would buy 2 for 10 gold coins",
                                                "Herb: gone (sold or taken back)"]


def test_an_older_status_without_results_shows_its_lines_and_a_search_leaves_the_detail_alone(made: Any) -> None:
    make, _host_ = made
    w = make()
    w.show_status({"job": "buy", "state": "reading", "started": 1.0, "lines": ["Stone: bought 2"]})
    assert w.detail.GetValue() == "Stone: bought 2"
    w.show_status({"job": "search", "state": "reading", "started": 2.0, "lines": ["reading all goods"],
                   "lots": [Lot(1, 100, "Stone", 1, 5).to_json()], "search": {"kind": "item"}})
    assert w.detail.GetValue() == "Stone: bought 2"
    w.show_status({"job": "buy", "state": "reading", "started": 3.0, "lines": [], "results": []})
    assert w.detail.GetValue() == ""


def test_a_new_search_clears_the_old_detail(made: Any) -> None:
    make, _host_ = made
    w = make()
    w.detail.ChangeValue("Stone: bought 2")
    w.kind.SetSelection(2)
    w.sync_kind()
    w.seller_ids.SetValue("12")
    w.start_search()
    assert w.detail.GetValue() == ""
