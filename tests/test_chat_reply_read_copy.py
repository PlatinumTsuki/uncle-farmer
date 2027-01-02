"""Messages, Reply to the last private message: the conversation with whoever wrote last, in the Chat window of
the game that got it."""
from __future__ import annotations

from collections.abc import Iterator
from types import MethodType
from typing import Any

import pytest
import wx

from unclefarmer import chat, settings, shortcuts
from unclefarmer.gui import chat as gui
from unclefarmer.gui.main import action_menu_states
from unclefarmer.gui.mainparts.talk import TalkMixin
from conftest import returning


@pytest.fixture
def host(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """A stand-in main window with two games, each with its chat feed; no window is ever shown."""
    app = wx.GetApp() or wx.App(False)
    monkeypatch.setattr(gui.ChatFrame, "Show", returning(True))
    monkeypatch.setattr(gui.ChatFrame, "Raise", returning(None))
    window: Any = wx.Frame(None)
    window.s = settings.load_app()
    window.s["chat_filters"] = []
    window.games = [(1, settings.character_profile("Hero", 7, "S1"), ""),
                    (2, settings.character_profile("Alma", 8, "S1"), "")]
    window.chats = {1: chat.Feed(1), 2: chat.Feed(2)}
    opened: dict[int, gui.ChatFrame] = {}
    notices: list[str] = []
    window.chat_windows, window.messengers = opened, dict[int, Any]()
    window.said, window.say = notices, notices.append
    window.cached = window.snapshot = returning(None)
    window.character = MethodType(TalkMixin.character, window)
    window.selected_pid = returning(1)
    window.shortcut_table = shortcuts.defaults()
    for name in ("open_chat", "last_private", "reply_last"):
        setattr(window, name, MethodType(getattr(TalkMixin, name), window))
    yield window
    for frame in list(opened.values()):
        frame.Destroy()
    window.Destroy()
    app.ProcessPendingEvents()


def private(window: Any, pid: int, who: str, text: str, when: float, mine: bool = False, peer_id: int = 0) -> None:
    feed = window.chats[pid]
    feed.add(chat.PRIVATE, "" if mine else who, text, mine=mine, to=who if mine else None,
             peer_id=peer_id or (sum(map(ord, who)) + 1000))
    feed.buffers[chat.PRIVATE][-1]["when"] = when


def conversation(window: Any, pid: int) -> str:
    peer = window.chat_windows[pid].peer()
    return str(peer["name"]) if peer else ""


def test_with_no_private_message_it_says_so_and_opens_nothing(host: Any) -> None:
    host.chats[1].add("4", "Bob", "team line")                 # a channel line is not a private message
    private(host, 1, "Bob", "what we sent", 10.0, mine=True)
    host.reply_last()
    assert host.said == ["No private message yet."] and host.chat_windows == {}


def test_the_last_one_received_of_all_games_wins(host: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    private(host, 1, "Bob", "first", 10.0)
    private(host, 2, "Carol", "second", 20.0)
    private(host, 1, "Dan", "ours, later", 30.0, mine=True)
    focused: list[int] = []

    def focus(box: wx.TextCtrl) -> None:
        focused.append(box.GetId())
    monkeypatch.setattr(wx.TextCtrl, "SetFocus", focus)
    host.reply_last()
    assert host.said == [] and list(host.chat_windows) == [2]
    frame: gui.ChatFrame = host.chat_windows[2]
    assert frame.on_private() and conversation(host, 2) == "Carol"
    assert focused[-1] == frame.pm_text.GetId()


def test_filtered_lines_and_games_that_closed_are_passed_over(host: Any) -> None:
    private(host, 1, "Bob", "hello", 10.0)
    private(host, 1, "Spammer", "buy gold", 20.0)
    private(host, 2, "Carol", "hi", 30.0)
    host.s["chat_filters"] = [{"id": "1", "mode": "contains", "text": "buy gold", "enabled": True}]
    host.games = host.games[:1]                                # the second game is closed
    found = host.last_private()
    assert found is not None and found[0] == 1 and found[1]["peer"] == "Bob"


def test_the_server_learnt_since_the_line_came_still_finds_the_conversation(host: Any) -> None:
    private(host, 1, "Bob", "hello", 10.0)
    host.open_chat(1)
    frame = host.chat_windows[1]
    frame.refresh_people()
    assert frame.chat_with(host.chats[1], "2222")              # a chat begun since: the first row of People now
    assert conversation(host, 1) == "2222"
    host.chats[1].note_names({"server": 1, "players": []})     # the server is learnt: the keys change
    host.reply_last()
    assert conversation(host, 1) == "Bob"


def test_what_was_already_typed_stays(host: Any) -> None:
    private(host, 1, "Bob", "hello", 10.0)
    host.open_chat(1)
    frame = host.chat_windows[1]
    frame.pm_text.SetValue("half a sentence")
    host.reply_last()
    assert frame.pm_text.GetValue() == "half a sentence" and conversation(host, 1) == "Bob"


def test_the_key_works_in_the_chat_window_too_and_follows_the_player_s_choice(
        host: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    real = wx.AcceleratorTable
    tables: list[list[tuple[int, int, int]]] = []

    def table(entries: list[wx.AcceleratorEntry]) -> wx.AcceleratorTable:
        tables.append([(e.GetFlags(), e.GetKeyCode(), e.GetCommand()) for e in entries])
        return real(entries)
    monkeypatch.setattr(wx, "AcceleratorTable", table)
    host.open_chat(1)
    frame: gui.ChatFrame = host.chat_windows[1]
    assert tables[-1] == [(wx.ACCEL_CTRL | wx.ACCEL_SHIFT, ord("Y"), frame.reply_command)]
    host.shortcut_table["messages_reply_last"] = shortcuts.Shortcut("", shortcuts.IN_APP)
    frame.set_reply_key()
    assert tables[-1] == []
    calls: list[bool] = []
    host.reply_last = lambda: calls.append(True)
    event = wx.CommandEvent(wx.wxEVT_MENU, frame.reply_command)
    frame.GetEventHandler().ProcessEvent(event)
    assert calls == [True]


def test_a_key_the_player_gave_to_something_else_stays_theirs() -> None:
    table, problems = shortcuts.parse("run_walk = ctrl+shift+y = inapp\n")
    assert table["run_walk"].keys == "Ctrl+Shift+Y" and table["messages_reply_last"].keys == ""
    assert len(problems) == 1


def test_the_entry_is_never_greyed() -> None:
    states = action_menu_states(available=False, running=False, any_running=False, has_items=False,
                                has_messengers=False, selected=None)
    assert states["messages_reply_last"]
