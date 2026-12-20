# pyright: reportPrivateUsage=false
"""The character window: Save keeps what the window does not show (the respawn rule, a key typed by
hand for a potion it still uses), Copy changes nothing when its second list can't be read, Advanced
refuses an empty key the bot always presses, and Scan now says it is reading the game."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from conftest import returning  # noqa: E402
from unclefarmer import scan, settings, speech  # noqa: E402
from unclefarmer.link import AgentError  # noqa: E402

HERO = settings.character_profile("Hero", 7, "S1")
BOB = settings.character_profile("Bob", 9, "S1")


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    window = wx.Frame(None)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


def noting(said: list[str], what: str | None = None) -> Callable[..., None]:
    """A stand-in for the window's error box: what it was told goes into said (or just `what`)."""
    def note(_parent: object, text: str, _title: str = "") -> None:
        said.append(what or text)
    return note


def saved(character: str) -> dict[str, Any]:
    return settings.load_profile(character)


# ---------------------------------------------------------------- Save
def test_save_keeps_a_respawn_rule_and_a_potion_key_the_window_does_not_show(frame: Any) -> None:
    from unclefarmer.gui.profile import ProfileDialog
    settings.save_profile(HERO, {"respawn": "map", "hp_key": "f5", "mp_key": "f6"})
    d = ProfileDialog(frame, HERO)
    d.EndModal = returning(None)                                       # type: ignore[method-assign]
    try:
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    again = saved(HERO)
    assert again["respawn"] == "map"
    assert again["hp_key"] == "f5" and again["mp_key"] == "f6"        # the same potion: its typed key stays


def test_save_gives_a_potion_its_own_key_again_when_the_potion_is_another(frame: Any) -> None:
    from unclefarmer.gui.profile import ProfileDialog
    settings.save_profile(HERO, {"hp_potion": "Old Potion", "hp_key": "f5"})
    d = ProfileDialog(frame, HERO)
    d.EndModal = returning(None)                                       # type: ignore[method-assign]
    try:
        hp = d.potion_ui["hp"]
        assert "auto" in hp["values"] and "Old Potion" in hp["values"]
        hp["choice"].SetSelection(hp["values"].index("auto"))           # the player picks another potion
        d.on_ok(wx.CommandEvent())
    finally:
        d.Destroy()
    again = saved(HERO)
    assert again["hp_potion"] == "auto" and again["hp_key"] == "auto"


def test_the_heal_skill_box_does_not_promise_half_hp(frame: Any) -> None:
    from unclefarmer.gui.profile import ProfileDialog
    d = ProfileDialog(frame, HERO)
    try:
        assert "half" not in d.heal_skill.GetLabel()                   # the limit is a setting (Advanced, Low HP)
    finally:
        d.Destroy()


# ---------------------------------------------------------------- Copy from another character
def test_a_copy_whose_second_list_can_not_be_read_changes_neither_list(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import profile as gui
    settings.save_profile(BOB, {"trigger_sequences": {"before": {"steps": [{"action": "sell_shards", "enabled": True}]},
                                                      "after": {"steps": "not a list"}}})
    monkeypatch.setattr(gui, "other_characters", returning([BOB]))
    said: list[str] = []

    class Picker:
        def __init__(self, *_a: Any) -> None: ...

        def __enter__(self) -> "Picker":
            return self

        def __exit__(self, *_a: Any) -> None: ...

        def ShowModal(self) -> int:
            return wx.ID_OK

        def picked(self) -> tuple[str, list[str], bool]:
            return BOB, ["before", "after"], True
    monkeypatch.setattr(gui, "CopyFromDialog", Picker)
    monkeypatch.setattr(gui, "error", noting(said))
    d = gui.ProfileDialog(frame, HERO)
    try:
        before = d.trigger_editors["before"].value()
        d.on_copy()
        assert said and "couldn't be copied" in said[0]
        assert d.trigger_editors["before"].value() == before            # the list that could be read is not half put in
    finally:
        d.Destroy()


# ---------------------------------------------------------------- Advanced
def test_advanced_refills_an_empty_key_the_bot_always_presses(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import profile as gui
    p = settings.load_profile(HERO)
    p["discard_key"] = ""                                              # a profile written by hand
    said: list[str] = []
    refused: list[str] = []
    monkeypatch.setattr(gui, "info", noting(said))
    monkeypatch.setattr(gui, "error", noting(refused))
    d = gui.AdvancedDialog(frame, HERO, p)
    ended: list[int] = []
    d.EndModal = ended.append                                          # type: ignore[method-assign]
    try:
        d.keys["discard_key"] = "  "                                   # emptied in the window
        d.on_ok(wx.CommandEvent())
        # not a refusal: the default comes back, the player is told, and OK goes through
        assert refused == [] and len(said) == 1 and "Discard item" in said[0]
        assert ended and p["discard_key"] == settings.PROFILE_DEFAULTS["discard_key"]
    finally:
        d.Destroy()


# ---------------------------------------------------------------- Scan now
def test_scan_now_says_it_is_reading_the_game_before_the_window_waits(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import profile as gui
    events: list[str] = []
    monkeypatch.setattr(gui, "games", returning([(5, HERO, "")]))
    def speak(text: str, interrupt: bool = False) -> bool:
        events.append("said: " + text)
        return True
    monkeypatch.setattr(speech, "speak", speak)

    class Link:
        def __init__(self, pid: int, timeout: float) -> None: ...

        def __enter__(self) -> "Link":
            return self

        def __exit__(self, *_a: Any) -> None: ...

    def read(a: Any, folder: str) -> dict[str, Any]:
        events.append("read")
        raise AgentError("closed")
    monkeypatch.setattr(gui, "AgentLink", Link)
    monkeypatch.setattr(scan, "scan", read)
    monkeypatch.setattr(gui, "error", noting(events, "error"))
    d = gui.ProfileDialog(frame, HERO)
    try:
        d.on_scan(wx.CommandEvent())
    finally:
        d.Destroy()
    assert events == ["said: Reading the game...", "read", "error"]
