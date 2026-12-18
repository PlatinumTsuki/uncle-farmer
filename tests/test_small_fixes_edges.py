# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnusedImport=false
"""Edges of the small fixes: a market window that takes off an item another window already took off, the
box shown after a rename (OK only, warning sign), a long list of uses, and every voice mode at a run's end."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from test_game_speech_run_end import run_ended  # noqa: E402
from test_market_saved_shared import made, names  # noqa: E402, F401
from test_rename_references import add_schedule, files, frame, plan_dialog  # noqa: E402, F401

from unclefarmer.engine import plan as plans, uses  # noqa: E402
from unclefarmer import settings  # noqa: E402
from unclefarmer.engine import market  # noqa: E402


def test_an_item_another_window_already_took_off_is_not_an_error_and_not_put_back(
        made: Callable[[], Any], monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    market.write_file(market.SAVED_FILE, {"items": [{"name": "Stone"}, {"name": "Herb"}], "sellers": []})
    first, second = made(), made()
    second.items.Select(0)
    second.forget()                                             # Stone off in the second window
    errors: list[str] = []
    from unclefarmer.gui import market as window

    def error(_parent: object, message: str, _title: str | None = None) -> None:
        errors.append(message)
    monkeypatch.setattr(window, "error", error)
    first.items.Select(0)                                       # the first still lists Stone
    first.forget()
    assert errors == [] and names() == ["Herb"]
    assert [i["name"] for i in first.saved["items"]] == ["Herb"] and first.items.GetItemCount() == 1


def test_the_box_after_a_rename_is_a_warning_with_OK_only(frame: Any,  # noqa: F811
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    add_schedule("plan:Night")
    styles: list[int] = []

    def box(message: str, caption: str = "", style: int = wx.OK, *_a: object) -> int:
        styles.append(style)
        return wx.OK
    monkeypatch.setattr(wx, "MessageBox", box)
    d = plan_dialog(frame, "Night")
    try:
        d.name.SetValue("Dawn")
        d.on_ok(None)
    finally:
        d.Destroy()
    assert len(styles) == 1 and styles[0] & wx.ICON_WARNING and not styles[0] & (wx.YES_NO | wx.CANCEL)


def test_a_long_list_of_uses_is_cut_after_the_most_lines_and_counted() -> None:
    for _ in range(uses.MOST + 2):
        add_schedule("plan:Night")
    text = uses.renamed(uses.PLAN, "Night", "Dawn")
    assert text is not None and "and 2 more" in text
    assert text.count("\n") < 20                                # a short box, not the whole list


def test_a_plan_that_is_not_in_the_files_has_nothing_to_say() -> None:
    assert uses.renamed(uses.PLAN, "Nothing like it", "Dawn") is None
    assert plans.names() == []


@pytest.mark.parametrize("now,gives_back", [("running", True), ("never", True), ("front", True), ("always", False)])
def test_every_mode_the_player_may_have_at_the_end_of_a_run_that_muted_the_game(now: str, gives_back: bool) -> None:
    settings.save_profile("Hero", {"game_speech": now})
    assert ("speech on" in run_ended("running").sent) is gives_back


def test_a_mode_the_file_does_not_know_is_the_default_one_at_the_end() -> None:
    settings.save_profile("Hero", {"game_speech": "loud"})      # not one of the modes: the app's, "running"
    assert "speech on" in run_ended("always").sent
