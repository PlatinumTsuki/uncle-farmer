"""Tools, XP loser: the number of "Lose experience".

The real window (gui/xploss.py), the real script.Runner and the real xploss.run; only the game is
pretend (test_xploss.Game).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from unclefarmer import settings
from unclefarmer.engine import script, xploss
from unclefarmer.engine.bot import Stopped
from conftest import as_bot, returning
from test_xploss import Game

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


def dialog(frame: Any, monkeypatch: pytest.MonkeyPatch, saved: dict[str, Any] | None = None) -> Any:
    from unclefarmer.gui import xploss as window
    p = settings.load_profile("Hero")
    if saved is not None:
        p["xp_loser"] = saved
    settings.save_profile("Hero", p)
    monkeypatch.setattr(window.wx, "MessageBox", returning(None))
    d = window.XpLoserDialog(frame, "Hero", returning({"self": {"sheet": {"xp_needed": 30000}}}))
    d.EndModal = returning(None)              # type: ignore[method-assign]
    return d


def choose(d: Any, mode: str) -> None:
    """The player picks a mode in the list, as the screen reader user does with the arrows."""
    d.mode.SetSelection(xploss.MODES.index(mode))
    d.mode.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.wxEVT_CHOICE, d.mode.GetId()))


def test_choosing_lose_does_not_start_with_the_whole_need_as_the_amount(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    d = dialog(frame, monkeypatch)            # a fresh character: "at least", field = 30000 (now)
    try:
        choose(d, "lose")
        d.done(wx.ID_OK)
    finally:
        d.Destroy()
    assert settings.load_profile("Hero")["xp_loser"]["lose"] == 0      # nothing the player typed


def test_each_mode_shows_its_own_saved_number(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    d = dialog(frame, monkeypatch, {"mode": "lose", "lose": 1000, "until_needed": 50000})
    try:
        assert d.amount.GetValue() == 1000
        choose(d, "until")
        assert d.amount.GetValue() == 50000
        choose(d, "lose")
        assert d.amount.GetValue() == 1000
    finally:
        d.Destroy()


class Scripted(Game):
    """What script.Runner asks of the bot on top of the XP loser's."""
    kills = 0
    day_pending = False

    def minutes(self) -> float:
        return 0.0

    def day_gate(self) -> None: ...


@pytest.fixture
def pretend_world(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(xploss.pets, "recall", returning(None))
    monkeypatch.setattr(xploss.beasts, "off", returning(None))
    monkeypatch.setattr(xploss.town, "nearest", returning(None))
    monkeypatch.setattr(xploss.atlas, "safe_zones", returning([]))
    monkeypatch.setattr(xploss, "attack_key", returning(("j", None, None)))


def test_an_interrupted_lose_carried_on_does_not_lose_it_all_again(pretend_world: None) -> None:
    cfg = {"mode": "lose", "lose": 1500, "where": "guard"}
    first = Scripted(xp=1000, loss=500)
    first.p["xp_loser"] = cfg
    runner = script.Runner(as_bot(first), "lose_xp\n")
    rows: list[dict[str, Any]] = []
    die = first.handle_death

    def die_then_lose_the_game() -> None:
        try:
            die()
        finally:
            if first.deaths == 2:                       # 1000 of the 1500 lost
                row = runner.position()                 # as Run.save_place takes it
                assert row is not None
                rows.append(row)
                first.stop_event.set()                  # the game is lost here
    first.handle_death = die_then_lose_the_game         # type: ignore[method-assign]
    with pytest.raises(Stopped):
        runner.run()
    assert first.xp == 2000

    again = Scripted(xp=first.xp, loss=500)             # the game opened again
    again.p["xp_loser"] = dict(cfg)
    carried = script.Runner(as_bot(again), "lose_xp\n")
    carried.resume_from(rows[0])
    carried.run()
    assert again.xp == 1000 + 1500                      # 1500 lost in all, not 1000 + 1500


def test_the_number_typed_for_the_other_mode_is_saved_too(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    d = dialog(frame, monkeypatch, {"mode": "until", "until_needed": 50000, "lose": 0})
    try:
        choose(d, "lose")
        d.amount.SetValue(5000)
        choose(d, "until")
        d.amount.SetValue(40000)
        d.done(wx.ID_OK)
    finally:
        d.Destroy()
    saved = settings.load_profile("Hero")["xp_loser"]
    assert (saved["mode"], saved["until_needed"], saved["lose"]) == ("until", 40000, 5000)


def test_a_number_never_touched_for_the_other_mode_is_left_as_it_was(frame: Any,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    d = dialog(frame, monkeypatch, {"mode": "lose", "lose": 1000, "until_needed": 0})
    try:
        d.done(wx.ID_OK)
    finally:
        d.Destroy()
    saved = settings.load_profile("Hero")["xp_loser"]
    assert (saved["mode"], saved["lose"], saved["until_needed"]) == ("lose", 1000, 0)
