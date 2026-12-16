"""The construction report is one file for the whole PC, and two characters may be in two gangs: a
character publishes only the report it read itself (a report kept by an older version is told by its
reader's name), and the window says so before asking."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import as_bot, stand_in

from test_construction_scan import ELDER, Game, auto_game, typed as typed  # noqa: F401  (a fixture)
from unclefarmer import settings
from unclefarmer.engine import chores, constructionscan as hr

ROWS = [["highland 38 wall", 80.0]]
TEXT = hr.TITLE + ": highland 38 wall 80.0%"
HERO = settings.character_profile("Hero", 7, "S1")
HERO_S2 = settings.character_profile("Hero", 7, "S2")
BOB = settings.character_profile("Bob", 9, "S1")


def keep(**over: Any) -> None:
    hr.jsonio.save(hr._path(), dict({"at": "2026-12-01 10:00", "by": "Hero", "rows": ROWS}, **over))  # pyright: ignore[reportPrivateUsage]


def player(key: str | None = HERO, name: str = "Hero") -> Game:
    g = Game()
    g.character = name
    if key is not None:
        g.profile_key = key                                  # type: ignore[attr-defined]
    g.log = lambda line, speak=False: None                   # type: ignore[attr-defined]
    g.chat = [{"name": name, "text": TEXT}]
    return g


def test_a_character_publishes_the_report_it_read_itself(typed: list[str]) -> None:
    keep(by_key=HERO)
    hr.publish(as_bot(player()), "broadcast")
    assert typed == [TEXT]


def test_another_characters_report_is_never_sent(typed: list[str]) -> None:
    keep(by="Bob", by_key=BOB)
    g = player()
    with pytest.raises(chores.Stopped, match="read by Bob"):
        hr.publish(as_bot(g), "broadcast")
    assert typed == [] and g.chosen == []                    # not even the Action menu was opened


def test_the_same_name_on_another_server_is_another_character(typed: list[str]) -> None:
    keep(by_key=HERO_S2)
    with pytest.raises(chores.Stopped, match="scan with this character first"):
        hr.publish(as_bot(player()), "system")
    assert typed == []


def test_a_key_that_gained_its_server_is_still_the_same_character(typed: list[str]) -> None:
    keep(by_key=settings.character_profile("Hero", 7))      # saved before the server was known
    hr.publish(as_bot(player()), "broadcast")
    assert typed == [TEXT]


def test_a_report_of_an_older_version_is_told_by_its_reader_name(typed: list[str]) -> None:
    keep()                                                   # no key kept: only "by": "Hero"
    hr.publish(as_bot(player()), "broadcast")
    assert typed == [TEXT]
    typed.clear()
    keep(by="Bob")
    with pytest.raises(chores.Stopped, match="read by Bob"):
        hr.publish(as_bot(player()), "broadcast")
    assert typed == []


def test_a_report_with_no_reader_is_not_sent(typed: list[str]) -> None:
    keep(by="")
    with pytest.raises(chores.Stopped, match="scan with this character first"):
        hr.publish(as_bot(player()), "broadcast")
    assert typed == []


def test_the_scan_notes_who_read_it(typed: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    g, _logged = auto_game(monkeypatch, 62.0, ELDER)
    g.profile_key = HERO                                     # type: ignore[attr-defined]
    report = hr.scan(as_bot(g))
    assert report["by"] == "Hero" and report["by_key"] == HERO and (hr.load() or {})["by_key"] == HERO


def test_a_schedule_still_scans_then_publishes_its_own_report(typed: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    keep(by="Bob", by_key=BOB)                               # the last report on the PC is someone else's
    g, _logged = auto_game(monkeypatch, 62.0, ELDER)
    g.profile_key = HERO                                     # type: ignore[attr-defined]
    text = hr.TITLE + ": Level 5 Supply Camp 62.0%"
    g.chat = [{"name": "Hero", "text": text}]
    hr.scan_and_publish(as_bot(g), "system")
    assert typed == [text]


def test_the_reader_of_a_report_is_told_by_written_by() -> None:
    report = {"by": "Hero", "by_key": HERO}
    assert hr.written_by(report, HERO) and not hr.written_by(report, BOB) and not hr.written_by(report, None)
    assert not hr.written_by(report, "")
    assert hr.written_by({"by": "Hero"}, "Hero") and hr.written_by({"by": "Hero"}, HERO)
    assert not hr.written_by({}, HERO)


# ---------------------------------------------------------------- the window
wx = pytest.importorskip("wx")
from unclefarmer.gui import chores as chores_gui  # noqa: E402


@pytest.fixture
def app() -> Any:
    return wx.GetApp() or wx.App(False)


@pytest.mark.parametrize("character,publish", [(HERO, True), (BOB, False)])
def test_the_window_only_offers_to_publish_the_characters_own_report(app: Any, monkeypatch: pytest.MonkeyPatch,
                                                                     character: str, publish: bool) -> None:
    monkeypatch.setattr(chores_gui.constructionscan, "load", stand_in(hr.load, lambda: {"by": "Hero", "by_key": HERO, "rows": ROWS}))
    parent = wx.Frame(None)
    try:
        d = chores_gui.ConstructionScanDialog(parent, True, character)
        assert {k: b.IsEnabled() for k, b in d.buttons.items()} == {"scan": True, "copy": True, "publish": publish}
        notes = [w.GetLabel() for w in d.GetChildren() if isinstance(w, wx.StaticText) and "read by Hero" in w.GetLabel()
                 and "To publish" in w.GetLabel()]
        assert bool(notes) is not publish
        d.Destroy()
    finally:
        parent.Destroy()
