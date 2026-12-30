"""The farming spot editor: a spot's map is never changed by opening and saving it, and "Area around me"
only measures on the spot's own map."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from unclefarmer import atlas
from unclefarmer.engine import plan as plans
from unclefarmer.gui import plan as gui_plan

wx = pytest.importorskip("wx")

FIELD = 5281                                                # a map with monster zones
NO_MONSTERS = next(mid for mid, _label in atlas.all_maps()
                   if mid not in {m for m, _l, _e in atlas.farming_maps()})
OTHER_FIELD = next(mid for mid, _l, _e in atlas.farming_maps() if mid != FIELD)
UNKNOWN = 987654321


def snap(map_id: int | None, x: int = 100, y: int = 90) -> dict[str, Any]:
    return {"self": {"x": x, "y": y, "level": 50}, "map": {"id": map_id}}


@pytest.fixture(autouse=True)
def said(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The messages the dialog would show; none is shown in a test."""
    out: list[str] = []

    def info(_parent: object, text: str, _title: str | None = None) -> None:
        out.append(text)

    monkeypatch.setattr(gui_plan, "info", info)
    return out


def collector(errors: list[str]) -> Callable[[object, str], None]:
    """A stand-in for the error box that keeps what it was asked to show."""
    def error(_parent: object, text: str) -> None:
        errors.append(text)
    return error


def not_modal(_code: int) -> None:
    """A stand-in for EndModal: the dialog is not shown modally in a test."""


class Open:
    def __init__(self, map_id: int, game: dict[str, Any] | None = None, **fields: Any) -> None:
        self.app = wx.GetApp() or wx.App(False)
        self.frame = wx.Frame(None)
        self.dialog = gui_plan.StepDialog(self.frame, dict(plans.new_step(map_id), **fields), lambda: game)

    def __enter__(self) -> Any:
        return self.dialog

    def __exit__(self, *_exc: object) -> None:
        self.dialog.Destroy()
        self.frame.Destroy()


def save(d: Any, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(d, "EndModal", not_modal)
    d.on_ok(None)
    return d.step


def test_the_boss_zone_box(monkeypatch: pytest.MonkeyPatch) -> None:
    with Open(FIELD) as d:
        assert not d.no_boss_zone.GetValue()
        d.no_boss_zone.SetValue(True)
        spot = save(d, monkeypatch)
    assert spot["bosses"] == "avoid" and "never in boss zones" in gui_plan.step_text(spot, several=False)
    with Open(FIELD, bosses="avoid") as d:
        assert d.no_boss_zone.GetValue()
        d.no_boss_zone.SetValue(False)
        spot = save(d, monkeypatch)
    assert spot["bosses"] == "seen" and "boss zones" not in gui_plan.step_text(spot, several=False)


def test_a_spot_on_a_farming_map_keeps_its_map() -> None:
    with Open(FIELD) as d:
        assert d.selected() == FIELD


def test_a_spot_on_a_map_without_monsters_keeps_its_map(monkeypatch: pytest.MonkeyPatch) -> None:
    with Open(NO_MONSTERS) as d:
        assert d.selected() == NO_MONSTERS and d.show_all.GetValue()
        assert save(d, monkeypatch)["map"] == NO_MONSTERS


def test_a_spot_on_a_map_the_atlas_no_longer_has_is_not_moved_to_another(monkeypatch: pytest.MonkeyPatch) -> None:
    errors: list[str] = []
    monkeypatch.setattr(gui_plan, "error", collector(errors))
    with Open(UNKNOWN) as d:
        assert d.selected() is None
        d.on_ok(None)
        assert errors == ["Choose a map."] and d.step["map"] == UNKNOWN
        d.maps.SetSelection(0)                            # the player picks one: that is the map
        assert d.selected() is not None
        assert save(d, monkeypatch)["map"] == d.selected()


def test_area_around_me_is_measured_on_the_spots_own_map() -> None:
    with Open(FIELD, snap(FIELD, 100, 90)) as d:
        d.on_around(None)
        assert not d.whole.GetValue()
        assert (d.x1.GetValue(), d.y1.GetValue(), d.x2.GetValue(), d.y2.GetValue()) == (60, 50, 140, 130)


def test_area_around_me_on_another_map_says_so_and_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    errors: list[str] = []
    monkeypatch.setattr(gui_plan, "error", collector(errors))
    with Open(FIELD, snap(OTHER_FIELD)) as d:
        before = (d.whole.GetValue(), d.x1.GetValue(), d.y1.GetValue(), d.x2.GetValue(), d.y2.GetValue())
        d.on_around(None)
        assert (d.whole.GetValue(), d.x1.GetValue(), d.y1.GetValue(), d.x2.GetValue(), d.y2.GetValue()) == before
        assert len(errors) == 1 and atlas.label(OTHER_FIELD) in errors[0] and atlas.label(FIELD) in errors[0]


def test_area_around_me_without_a_reading_says_the_game_isnt_readable(monkeypatch: pytest.MonkeyPatch) -> None:
    errors: list[str] = []
    monkeypatch.setattr(gui_plan, "error", collector(errors))
    with Open(FIELD, None) as d:
        d.on_around(None)
        assert errors == [gui_plan.NOT_SEEN] and d.whole.GetValue()


def test_area_around_me_when_the_map_is_not_read_still_works() -> None:
    with Open(FIELD, {"self": {"x": 100, "y": 90}, "map": {}}) as d:
        d.on_around(None)
        assert not d.whole.GetValue() and d.x2.GetValue() == 140
