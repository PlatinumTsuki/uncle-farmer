"""A tool window's "Check only" saves nothing (gui/checkonly.py): the job reads what the window
shows (engine/runner.py, for_now), the window shows it again, and the run says nothing was saved."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import wx
from conftest import as_bot, stand_in
from test_runner import FakeRunner, bot_of, make

from unclefarmer import paths, scan, settings
from unclefarmer.engine import buycollection, chores
from unclefarmer.engine import runner as R

SAID = "Check only: nothing was saved or bought."
WINDOWS = ("gem", "break", "enhance", "potions", "craftgear", "chores", "bounties", "dungeon", "gather", "xploss",
           "buycoll")


@pytest.fixture
def frame(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    monkeypatch.setattr(paths, "PROFILES", str(tmp_path))

    def answer(*_a: object, **_k: object) -> int:
        return int(wx.YES)
    monkeypatch.setattr(wx, "MessageBox", answer)
    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    settings.save_profile("Hero", settings.load_profile("Hero"))
    try:
        yield frame
    finally:
        frame.Destroy()
        app.Yield()


def game() -> dict[str, Any]:
    return {"self": {"name": "Hero", "x": 1, "y": 2, "sheet": {"level": 60}}, "map": {"id": 5281}}


def window(frame: Any, which: str) -> Any:
    """A tool's window, filled in enough for its Check only."""
    from unclefarmer.gui import buycollection as buy_gui, chores as chores_gui, craftgear, crafting, dungeon
    from unclefarmer.gui import gathering, potions, xploss
    # the crafting windows, by the profile key each one saves
    tools: dict[str, Any] = {cls.KEY: cls for cls in crafting.ToolDialog.__subclasses__()}
    keys = {"gem": "gem_maker", "break": "gem_breaker", "enhance": "enhancer"}
    if which in keys:
        d: Any = tools[keys[which]](frame, "Hero")
        if which == "break":
            d.weapon.SetValue(True)
    elif which == "potions":
        d = potions.PotionMakerDialog(frame, "Hero")
        d.fuse_up.SetSelection(1)
    elif which == "craftgear":
        d = craftgear.CraftGearDialog(frame, "Hero")
        if not d.lines:
            d.lines.append({"level": 30, "class": "Warrior", "piece": "fighter's Courage", "quality": "common",
                            "count": 1})
    elif which == "chores":
        d = chores_gui.ChoresDialog(frame, "Hero")
    elif which == "bounties":
        d = chores_gui.BountiesDialog(frame, "Hero")
        next(iter(d.officers.values())).SetValue(True)
    elif which == "dungeon":
        d = dungeon.DungeonDialog(frame, "Hero", game)
    elif which == "gather":
        d = gathering.GatheringDialog(frame, "Hero", game)
        d.gang.SetValue(False)
    elif which == "xploss":
        d = xploss.XpLoserDialog(frame, "Hero", game)
        d.amount.SetValue(1000)
    else:
        d = buy_gui.BuyCollectionDialog(frame, "Hero")
        d.others.SetValue("Milkfish")
    return d


def press(d: Any, label: str) -> list[int]:
    """The window's own button pressed; the codes it closed with."""
    codes: list[int] = []
    d.EndModal = codes.append

    def walk(w: Any) -> Iterator[Any]:
        for child in w.GetChildren():
            yield child
            yield from walk(child)
    button = next(w for w in walk(d) if isinstance(w, wx.Button) and w.GetLabel() == label)
    event = wx.CommandEvent(wx.wxEVT_BUTTON, button.GetId())
    event.SetEventObject(button)
    button.GetEventHandler().ProcessEvent(event)
    return codes


def on_file() -> bytes:
    return Path(settings.profile_path("Hero")).read_bytes()


@pytest.mark.parametrize("which", WINDOWS)
def test_check_only_writes_nothing_and_start_still_saves(frame: Any, which: str) -> None:
    from unclefarmer.gui.checkonly import CHECK, START
    before = on_file()
    d = window(frame, which)
    try:
        assert press(d, "&Check only") == [CHECK]
        assert on_file() == before
        used: dict[str, Any] = d.for_now
        assert used                                                    # the job is given what the window shows
    finally:
        d.Destroy()
    d = window(frame, which)
    try:
        assert press(d, "Sta&rt") == [START]
        assert on_file() != before and d.for_now is None
        saved = settings.load_profile("Hero")
        for key, value in used.items():
            assert saved[key] == value, key
    finally:
        d.Destroy()


def test_the_bought_today_count_typed_for_a_check_is_not_written(frame: Any) -> None:
    from unclefarmer.gui.checkonly import CHECK
    buycollection.set_bought_today("Hero", 20)
    d = window(frame, "buycoll")
    try:
        d.today.SetValue(490)
        assert press(d, "&Check only") == [CHECK]
        assert d.for_now["buy_collection"][buycollection.TYPED_TODAY] == 490
        assert buycollection.bought_today("Hero") == 20
    finally:
        d.Destroy()
    d = window(frame, "buycoll")                                       # shown again, and Save keeps it
    try:
        assert d.today.GetValue() == 490
        press(d, "Save")
        assert buycollection.bought_today("Hero") == 490
        assert buycollection.TYPED_TODAY not in settings.load_profile("Hero")["buy_collection"]
    finally:
        d.Destroy()


@pytest.mark.parametrize("since", ["a new game day", "something bought"])
def test_a_count_typed_for_a_check_is_dropped_once_it_is_out_of_date(
        frame: Any, monkeypatch: pytest.MonkeyPatch, since: str) -> None:
    from unclefarmer import daily
    day = ["2026-10-26"]
    monkeypatch.setattr(daily, "game_day", stand_in(daily.game_day, lambda now=None: day[0]))
    buycollection.set_bought_today("Hero", 20)
    d = window(frame, "buycoll")
    try:
        d.today.SetValue(150)
        press(d, "&Check only")
    finally:
        d.Destroy()
    if since == "a new game day":
        day[0], now = "2026-10-27", 0
    else:
        now = 60
        buycollection.set_bought_today("Hero", now)             # a script or a schedule bought meanwhile
    d = window(frame, "buycoll")
    try:
        assert d.today.GetValue() == now
        press(d, "Save")
        assert buycollection.bought_today("Hero") == now
        assert set(settings.load_profile("Hero")["buy_collection"]) == {"items", "max_price", "daily", "sell_after",
                                                                        "when_heavy"}
    finally:
        d.Destroy()


def test_a_count_left_alone_is_read_by_the_check_itself(frame: Any) -> None:
    buycollection.set_bought_today("Hero", 20)
    d = window(frame, "buycoll")
    try:
        press(d, "&Check only")
        assert buycollection.TYPED_TODAY not in d.for_now["buy_collection"]
    finally:
        d.Destroy()


def test_the_job_counts_from_a_typed_count_only_for_a_check(frame: Any) -> None:
    buycollection.set_bought_today("Hero", 20)
    bot = as_bot(SimpleNamespace(profile_key="Hero"))
    cfg = buycollection.config({"buy_collection": {buycollection.TYPED_TODAY: 490}})
    assert buycollection._Run(bot, cfg, True).left == 10      # pyright: ignore[reportPrivateUsage]
    assert buycollection._Run(bot, cfg, False).left == 480    # pyright: ignore[reportPrivateUsage]


def test_the_window_shows_what_was_checked_again_until_saved_or_cancelled(frame: Any) -> None:
    d = window(frame, "gem")
    try:
        d.keep_arnebia.SetValue(55555)
        press(d, "&Check only")
    finally:
        d.Destroy()
    d = window(frame, "gem")
    try:
        assert d.keep_arnebia.GetValue() == 55555 and settings.load_profile("Hero")["gem_keep_arnebia"] == 20000
    finally:
        d.Destroy()
    d = window(frame, "enhance")                                       # another window shows the saved value
    try:
        assert d.keep_arnebia.GetValue() == 20000
    finally:
        d.Destroy()
    d = window(frame, "gem")
    try:
        d.forget()                                                     # Cancel (gui/mainparts/editing.py)
    finally:
        d.Destroy()
    d = window(frame, "gem")
    try:
        assert d.keep_arnebia.GetValue() == 20000
    finally:
        d.Destroy()


@pytest.mark.parametrize("saved_before", [False, True])     # a profile whose chores were never saved, or were
def test_what_was_checked_in_daily_chores_outlives_a_save_of_the_bounties(frame: Any, saved_before: bool) -> None:
    from unclefarmer.gui.checkonly import CHECK, START
    if saved_before:
        d = window(frame, "chores")
        try:
            press(d, "Sa&ve")
        finally:
            d.Destroy()
    d = window(frame, "chores")
    try:
        d.donation.SetSelection(1)
        d.construction.SetSelection(2)
        press(d, "&Check only")
    finally:
        d.Destroy()
    d = window(frame, "bounties")                                      # its Start saves the same setting
    try:
        assert press(d, "Sta&rt") == [START]
    finally:
        d.Destroy()
    d = window(frame, "chores")
    try:
        assert (d.donation.GetSelection(), d.construction.GetSelection()) == (1, 2)
        press(d, "Sa&ve")
        saved = chores.config(settings.load_profile("Hero"))
        assert saved["construction"] == 2 and saved["donation"] != "off" and saved["bounty_officers"]
    finally:
        d.Destroy()
    d = window(frame, "bounties")                                      # ... and the other way about
    try:
        for box in d.officers.values():
            box.SetValue(True)
        assert press(d, "&Check only") == [CHECK]
    finally:
        d.Destroy()
    d = window(frame, "chores")
    try:
        d.construction.SetSelection(1)
        press(d, "Sa&ve")
    finally:
        d.Destroy()
    from unclefarmer.gui import chores as chores_gui
    d = chores_gui.BountiesDialog(frame, "Hero")
    try:
        assert all(box.GetValue() for box in d.officers.values())
        assert d.cfg["construction"] == 1                              # saved since: that stands
    finally:
        d.Destroy()


@pytest.mark.parametrize("saved, was, checked, shown", [
    ({"a": 1}, {"a": 1}, {"a": 2}, {"a": 2}),                          # untouched since: the checked value
    ({"a": 3}, {"a": 1}, {"a": 2}, {"a": 3}),                          # saved since: that stands
    ({"a": 1, "b": 5}, {"a": 1}, {"a": 2}, {"a": 2, "b": 5}),          # another entry saved since
    ({"a": 1, "old": 1}, {"a": 1, "old": 1}, {"a": 1}, {"a": 1}),      # an entry the window dropped
    ({"a": 1}, None, {"a": 2, "b": 3}, {"a": 1, "b": 3}),              # never saved when it was checked
    (7, 7, 8, 8), (9, 7, 8, 9),
])
def test_put_back_looks_entry_by_entry(saved: object, was: object, checked: object, shown: object) -> None:
    from unclefarmer.gui.checkonly import put_back
    assert put_back(saved, was, checked, {}) == shown


def test_a_value_saved_elsewhere_since_the_check_stands(frame: Any) -> None:
    d = window(frame, "gem")
    try:
        d.keep_arnebia.SetValue(55555)
        press(d, "&Check only")
    finally:
        d.Destroy()
    p = settings.load_profile("Hero")
    p["gem_keep_arnebia"] = 70000
    settings.save_profile("Hero", p)
    d = window(frame, "gem")
    try:
        assert d.keep_arnebia.GetValue() == 70000
    finally:
        d.Destroy()


def test_turrets_given_up_today_are_not_tried_again_for_a_check_but_are_once_saved(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import turretfire
    forgot: list[str] = []
    monkeypatch.setattr(turretfire, "forget_tries", forgot.append)

    def fill(d: Any) -> None:
        d.fire.SetValue(True)
        d.turrets.items[:] = [80]
        d.aim.SetSelection(turretfire.AIMS.index("own"))

    d = window(frame, "chores")
    try:
        fill(d)
        press(d, "&Check only")
        assert forgot == [] and chores.config(d.for_now)["fire_turrets"] == [80]
    finally:
        d.Destroy()
    d = window(frame, "chores")                  # the checked settings are shown: saving them is a change
    try:
        assert d.fire.GetValue() and d.turrets.items == [80]
        press(d, "Sa&ve")
        assert forgot == ["Hero"]
    finally:
        d.Destroy()


# ------------------------------------------------------------------- the job
class Learns(FakeRunner):
    """A check that reads the reserve from the window and learns a price, which the run saves."""

    seen: list[Any] = []

    def run(self) -> None:
        p = self.bot.p
        Learns.seen = [p["gem_keep_arnebia"], p["gem_maker"]]
        p["gem_fees"] = {"ruby": 100}
        settings.save_profile("Hero", p)


def errand(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **kw: Any) -> tuple[Any, list[tuple[str, bool]]]:
    """A Tools job on a game, with the profile really read and saved."""
    monkeypatch.setattr(paths, "PROFILES", str(tmp_path / "profiles"))
    settings.save_profile("Hero", settings.load_profile("Hero"))
    real = settings.load_profile
    kw.setdefault("runner", Learns)
    run, _links, logs, _done = make(monkeypatch, tmp_path, text="gem_maker check\n", **kw)
    monkeypatch.setattr(settings, "load_profile", real)

    def scanned(link: Any, character: str, game_folder: str = "") -> tuple[dict[str, Any], dict[str, Any]]:
        return real(character), {}
    monkeypatch.setattr(scan, "scan_and_save", scanned)
    run.kind, run.profile = "errand", "Hero"
    return run, logs


def test_the_job_reads_the_window_s_settings_and_no_save_of_the_run_writes_them(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, logs = errand(monkeypatch, tmp_path)
    run.for_now = {"gem_keep_arnebia": 55555, "gem_maker": {"gem": "ruby"}}
    run.run()
    assert Learns.seen == [55555, {"gem": "ruby"}]
    saved = settings.load_profile("Hero")
    assert saved["gem_keep_arnebia"] == 20000 and saved.get("gem_maker") != {"gem": "ruby"}
    assert saved["gem_fees"] == {"ruby": 100}                          # what it learnt is kept
    assert [line for line in logs if SAID in line[0]] == [(logs[[SAID in x for x, _s in logs].index(True)][0], True)]


def test_a_run_of_no_window_check_says_nothing_of_it(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, logs = errand(monkeypatch, tmp_path, runner=FakeRunner)
    run.run()
    assert bot_of(run).ran and not any(SAID in line for line, _speak in logs)


@pytest.mark.parametrize("how", ["stopped", "refused"])
def test_a_check_that_is_stopped_or_never_starts_still_says_it(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, how: str) -> None:
    class Stops(FakeRunner):
        def run(self) -> None:
            raise R.Stopped("stopped by you")

    run, logs = errand(monkeypatch, tmp_path, runner=Stops, agent=4 if how == "refused" else 27)
    run.for_now = {}                                  # nothing differs from what is saved: still a check
    run.run()
    assert sum(SAID in line for line, _speak in logs) == 1


def test_open_tool_gives_the_check_the_window_s_settings_and_cancel_forgets(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import crafting
    from unclefarmer.gui.checkonly import CHECK
    from unclefarmer.gui.mainparts import editing

    closing = [CHECK, wx.ID_CANCEL]
    forgot: list[bool] = []

    def show(d: Any) -> int:
        code = closing.pop(0)
        if code == CHECK:
            d.for_now = {"gem_keep_arnebia": 5}
        return code
    def forget(d: Any) -> None:
        forgot.append(True)

    def who(_window: Any) -> str:
        return "Hero"
    monkeypatch.setattr(crafting.GemBreakerDialog, "ShowModal", show)
    monkeypatch.setattr(crafting.GemBreakerDialog, "forget", forget)
    monkeypatch.setattr(editing, "active_profile", who)
    ran: list[tuple[str, Any]] = []

    def run_errand(text: str, title: str, pid: int, expect: str, for_now: Any = None) -> None:
        ran.append((text, for_now))
    frame.runs, frame.run_errand = {7: object()}, run_errand
    frame.selected_pid = lambda: 7
    editing.EditingMixin.open_tool(frame, "break")
    editing.EditingMixin.open_tool(frame, "break")
    assert ran == [("gem_breaker check\n", {"gem_keep_arnebia": 5})] and forgot == [True]
