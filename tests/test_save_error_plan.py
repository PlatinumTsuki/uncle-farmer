"""The farming plan's window: a refusal when saving takes the player to the tab and the field it is about
(the clock and the item are on "When to stop", the name and the spots on "Where to farm"), before it
is read out."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from unclefarmer.engine import plan as plans  # noqa: E402
from unclefarmer.gui import plan as gui  # noqa: E402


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


def spot(**own: Any) -> dict[str, Any]:
    return dict(map=5281, patrol="random", **own)


def dialog(frame: Any, seen: list[Any], name: str = "Plan", spots: list[dict[str, Any]] | None = None) -> Any:
    new = dict(plans.PLAN_DEFAULTS, name=name, spots=spots or [], end={"how": "start"})
    d = gui.PlanDialog(frame, new, lambda: None)
    seen.clear()                                # what the window did while it was built does not count
    return d


def tab_of(d: Any) -> str:
    nb = next(c for c in d.GetChildren() if isinstance(c, wx.Notebook))
    return nb.GetPageText(nb.GetSelection())


def show_tab(d: Any, title: str) -> None:
    nb = next(c for c in d.GetChildren() if isinstance(c, wx.Notebook))
    nb.SetSelection(next(i for i in range(nb.GetPageCount()) if nb.GetPageText(i) == title))


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """What the player is shown, in order: the focus and the message."""
    out: list[Any] = []
    def focused(window: Any) -> None:
        out.append(window)

    def said(_parent: Any, message: Any, _title: Any = None) -> None:
        out.append(message)

    monkeypatch.setattr(wx.Window, "SetFocus", focused)
    monkeypatch.setattr(gui, "error", said)
    return out


def test_a_clock_time_that_cannot_be_read_takes_you_to_when_to_stop(seen: list[Any], frame: Any) -> None:
    with dialog(frame, seen, spots=[spot()]) as d:
        d.clock_on.SetValue(True)
        d.limit_clock.SetValue("25:99")
        d.on_ok(None)
        assert tab_of(d) == "When to stop" and seen[0] is d.limit_clock and isinstance(seen[1], str)


def test_an_item_to_watch_that_is_missing_takes_you_to_when_to_stop(seen: list[Any], frame: Any) -> None:
    with dialog(frame, seen, spots=[spot()]) as d:
        d.item_on.SetValue(True)
        d.item.SetValue("")
        d.on_ok(None)
        assert tab_of(d) == "When to stop" and seen[0] is d.item


def test_a_missing_name_takes_you_back_to_where_to_farm(seen: list[Any], frame: Any) -> None:
    with dialog(frame, seen, name="", spots=[spot()]) as d:
        show_tab(d, "Where to end")
        d.on_ok(None)
        assert tab_of(d) == "Where to farm" and seen[0] is d.name


def test_a_plan_without_a_spot_takes_you_to_the_spots(seen: list[Any], frame: Any) -> None:
    with dialog(frame, seen) as d:
        show_tab(d, "When to stop")
        d.on_ok(None)
        assert tab_of(d) == "Where to farm" and seen[0] is d.steps


def test_a_spot_that_never_ends_takes_you_to_the_spots(seen: list[Any], frame: Any) -> None:
    with dialog(frame, seen, spots=[spot(), spot(drop_minutes=30)]) as d:
        show_tab(d, "Where to end")
        d.on_ok(None)
        assert plans.endless_spot(d.plan) == 0
        assert tab_of(d) == "Where to farm" and seen[0] is d.steps


def test_a_good_plan_is_not_moved(seen: list[Any], frame: Any) -> None:
    with dialog(frame, seen, spots=[spot(minutes=10)]) as d:
        show_tab(d, "When to stop")
        assert d.collect() is not None
        assert tab_of(d) == "When to stop" and seen == []
