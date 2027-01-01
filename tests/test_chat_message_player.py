"""A chat line's "Private message to this player", and Enter on a written line: the conversation with
its player, ready to type into; a voice line still plays."""
from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any, cast

import pytest
import wx

from unclefarmer import chat, settings
from unclefarmer.gui import chat as gui
from conftest import returning

if TYPE_CHECKING:
    from unclefarmer.gui.mainparts.base import FrameParts


@pytest.fixture
def window(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[gui.ChatFrame, Any, chat.Feed]]:
    app = wx.GetApp() or wx.App(False)
    host: Any = wx.Frame(None)
    host.s = settings.load_app()
    feed = chat.Feed(77)
    host.chat_windows, host.chats, host.messengers = {}, {77: feed}, {}
    notices: list[str] = []
    host.notices, host.say = notices, notices.append
    host.cached = host.snapshot = returning(None)
    host.character = returning(settings.character_profile("Hero", 7, "S1"))
    asked: list[str] = []
    host.asked = asked

    def ask(line: str) -> str:
        asked.append(line)
        return {"idof Bob": "2001", "idof Alice": "3005"}.get(line, "0")
    monkeypatch.setattr(feed, "_ask", ask)
    frame = gui.ChatFrame(cast("FrameParts", host), 77, "Hero - S1")
    yield frame, host, feed
    frame.Destroy()
    host.Destroy()
    app.ProcessPendingEvents()


def arrive(frame: gui.ChatFrame, feed: chat.Feed, channel: str, name: str, text: str, **more: Any) -> chat.Line:
    feed.add(channel, name, text, **more)
    line = feed.buffer(channel)[-1]
    frame.add(line)
    return line


def press_enter(monkeypatch: pytest.MonkeyPatch, frame: gui.ChatFrame, control: wx.Window) -> wx.KeyEvent:
    monkeypatch.setattr(wx.Window, "FindFocus", returning(control))
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(wx.WXK_RETURN)
    frame.on_key(event)
    return event


def focus_of(monkeypatch: pytest.MonkeyPatch, frame: gui.ChatFrame) -> list[str]:
    got: list[str] = []
    monkeypatch.setattr(frame.pm_text, "SetFocus", lambda: got.append("pm"))
    return got


def menu_of(monkeypatch: pytest.MonkeyPatch, frame: gui.ChatFrame, private: bool) -> dict[str, bool]:
    items: dict[str, bool] = {}

    def popup(menu: wx.Menu) -> bool:
        items.update((item.GetItemLabelText(), item.IsEnabled()) for item in menu.GetMenuItems())
        return True
    monkeypatch.setattr(frame.pm_list if private else frame.ch_list, "PopupMenu", popup)
    evt = wx.ContextMenuEvent(wx.EVT_CONTEXT_MENU.typeId)
    evt.SetPosition(wx.DefaultPosition)
    frame.message_menu(evt, private)
    return items


@pytest.mark.parametrize("channel, name, allowed", [
    ("4", "Bob", True), ("4", "Hero", False), ("4", "HERO", False), (chat.NOTICE, "", False),
    (chat.NOTICE, "Bob", False)])
def test_the_menu_offers_a_private_message_to_another_player_only(
        window: Any, monkeypatch: pytest.MonkeyPatch, channel: str, name: str, allowed: bool) -> None:
    frame, _host, feed = window
    frame.channel.SetSelection(frame.ch_keys.index(channel))
    frame.show_channel()
    arrive(frame, feed, channel, name, "hello")
    assert menu_of(monkeypatch, frame, False)["Private message to this player"] is allowed


@pytest.mark.parametrize("channel", ["4", "3", "2", "1", "0"])
def test_a_written_line_s_enter_opens_the_conversation(
        window: Any, monkeypatch: pytest.MonkeyPatch, channel: str) -> None:
    frame, _host, feed = window
    arrive(frame, feed, channel, "Bob", "hello")
    focused = focus_of(monkeypatch, frame)
    event = press_enter(monkeypatch, frame, frame.ch_list)
    assert not event.GetSkipped()               # taken: it reaches neither the list nor the box that gets the focus
    assert frame.on_private() and frame.peer()["id"] == 2001 and frame.peer()["name"] == "Bob"
    assert "Bob" in frame.pm_label.GetLabel() and focused == ["pm"]


def test_the_menu_entry_opens_the_conversation_and_keeps_one_already_there(
        window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, _host, feed = window
    arrive(frame, feed, chat.PRIVATE, "Bob", "earlier", peer_id=2001)
    arrive(frame, feed, chat.PRIVATE, "Alice", "later", peer_id=3005)
    arrive(frame, feed, "4", "Bob", "in team")
    focused = focus_of(monkeypatch, frame)
    frame.message_player(frame.ch_lines[-1])
    assert frame.on_private() and frame.peer_key() == "id:2001" and focused == ["pm"]
    assert [c["id"] for c in frame.convs] == [3005, 2001]          # no second conversation for the same player
    assert [x["text"] for x in frame.pm_lines] == ["earlier"]


def test_a_voice_line_s_enter_still_plays(window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, _host, feed = window
    played: list[str] = []

    def play(name: str) -> None:
        played.append(name)
    monkeypatch.setattr(feed, "play_voice", play)
    arrive(frame, feed, "4", "Bob", "", voice="v1")
    press_enter(monkeypatch, frame, frame.ch_list)
    assert played == ["v1"] and not frame.on_private()
    arrive(frame, feed, chat.PRIVATE, "Bob", "", peer_id=2001, voice="v2")
    frame.nb.ChangeSelection(1)
    frame.refresh_people("id:2001")
    press_enter(monkeypatch, frame, frame.pm_list)
    assert played == ["v1", "v2"]


def test_a_private_line_s_enter_goes_to_its_message_box_without_asking_the_game(
        window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, host, feed = window
    arrive(frame, feed, chat.PRIVATE, "", "my own words", mine=True, to="Bob", peer_id=2001)
    frame.nb.ChangeSelection(1)
    frame.refresh_people("id:2001")
    focused = focus_of(monkeypatch, frame)
    press_enter(monkeypatch, frame, frame.pm_list)                 # our own line: its correspondent
    assert frame.on_private() and frame.peer_key() == "id:2001" and focused == ["pm"]
    assert host.asked == [] and host.notices == []
    assert menu_of(monkeypatch, frame, True)["Private message to this player"] is True


@pytest.mark.parametrize("channel, name", [("4", "Hero"), (chat.NOTICE, "")])
def test_enter_on_a_line_of_no_other_player_says_so(
        window: Any, monkeypatch: pytest.MonkeyPatch, channel: str, name: str) -> None:
    frame, host, feed = window
    frame.channel.SetSelection(frame.ch_keys.index(channel))
    frame.show_channel()
    arrive(frame, feed, channel, name, "hello")
    press_enter(monkeypatch, frame, frame.ch_list)
    assert host.notices == ["This line isn't from another player."] and not frame.on_private()


def test_enter_with_no_line_says_what_it_said_before(window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, host, _feed = window
    press_enter(monkeypatch, frame, frame.ch_list)
    assert host.notices == ["Pick a voice message in Messages first."]


def test_a_sender_whose_id_isn_t_known_is_said_and_nothing_opens(
        window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, host, feed = window
    arrive(frame, feed, "4", "Zoe", "hello")
    press_enter(monkeypatch, frame, frame.ch_list)
    assert host.notices[-1].startswith("The game hasn't shown Zoe yet")
    assert not frame.on_private() and frame.convs == [] and frame.started == {}


def test_a_sender_in_sight_is_found_there(window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, host, feed = window
    host.snapshot = returning({"entities": [{"kind": "player", "name": "Zoe", "id": 99}]})
    arrive(frame, feed, "2", "Zoe", "hello")
    press_enter(monkeypatch, frame, frame.ch_list)
    assert frame.on_private() and frame.peer()["id"] == 99


def test_a_sender_named_with_digits_is_never_taken_for_an_id(
        window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, host, feed = window
    arrive(frame, feed, "4", "12345", "hello")
    press_enter(monkeypatch, frame, frame.ch_list)
    assert host.asked == ["idof 12345"] and not frame.on_private()
    assert feed.id_of("12345") == 12345                            # typed in New chat, it still is an id


def test_a_reply_begun_to_someone_else_is_dropped(window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, _host, feed = window
    alice = arrive(frame, feed, chat.PRIVATE, "Alice", "hi", peer_id=3005)
    frame.nb.ChangeSelection(1)
    frame.begin_reply(True, alice)
    frame.pm_text.SetValue("@Alice draft")
    frame.nb.ChangeSelection(0)
    arrive(frame, feed, "4", "Bob", "hello")
    press_enter(monkeypatch, frame, frame.ch_list)
    assert not frame.replies and frame.pm_text.GetValue() == "draft"
    assert "Bob" in frame.pm_label.GetLabel() and frame.peer()["id"] == 2001


def test_a_reply_begun_to_the_same_player_stays(window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, _host, feed = window
    bob = arrive(frame, feed, chat.PRIVATE, "Bob", "hi", peer_id=2001)
    frame.nb.ChangeSelection(1)
    frame.begin_reply(True, bob)
    frame.nb.ChangeSelection(0)
    arrive(frame, feed, "4", "Bob", "hello")
    press_enter(monkeypatch, frame, frame.ch_list)
    assert True in frame.replies and frame.pm_text.GetValue() == "@Bob "


def test_a_message_typed_after_enter_goes_to_that_player(window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, host, feed = window
    sent: list[tuple[int, str]] = []

    class Messenger:
        ready = True

        def send(self, to: int, name: str, text: str, *, first: bool, typed: bool) -> None:
            sent.append((to, text))
    host.messengers[77] = Messenger()
    arrive(frame, feed, "4", "Bob", "hello")
    press_enter(monkeypatch, frame, frame.ch_list)
    frame.pm_text.SetValue("hi Bob")
    frame.send()
    assert sent == [(2001, "hi Bob")]


def test_a_channel_line_of_another_server_opens_nothing(window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, host, feed = window
    feed.server = "S1"
    arrive(frame, feed, "4", "Bob", "hello")
    feed.server = "S2"                                     # the account switched: another Bob lives there
    press_enter(monkeypatch, frame, frame.ch_list)
    assert not frame.on_private() and frame.convs == [] and host.asked == []
    assert host.notices == ["Bob said this on server S1, not the one this game is on now: that name may be "
                            "another player here."]


def test_a_line_heard_before_the_server_was_known_is_of_it() -> None:
    feed = chat.Feed(77)
    feed.add("4", "Bob", "hello")
    feed.add(chat.NOTICE, "", "news")
    feed.note_names({"server": 1, "players": []})
    assert feed.buffer("4")[-1]["server"] == "S1" and feed.buffer("all")[-1]["server"] == "S1"
    assert "server" not in feed.buffer(chat.NOTICE)[-1]


class Now:
    """threading.Thread run at once."""

    def __init__(self, target: Any, **_kw: object) -> None:
        self.target = target

    def start(self) -> None:
        self.target()


def recorder(monkeypatch: pytest.MonkeyPatch, feed: chat.Feed) -> list[tuple[object, object]]:
    sent: list[tuple[object, object]] = []

    def send_voice(to: int | None = None, channel: str | None = None) -> None:
        sent.append((to, channel))

    def record_voice() -> None:
        return None

    def cancel_voice() -> None:
        sent.append(("cancelled", None))
    monkeypatch.setattr(feed, "send_voice", send_voice)
    monkeypatch.setattr(feed, "record_voice", record_voice)
    monkeypatch.setattr(feed, "cancel_voice", cancel_voice)
    monkeypatch.setattr(gui.threading, "Thread", Now)
    return sent


def test_a_team_recording_goes_to_the_team_after_enter_on_a_line(window: Any,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    frame, _host, feed = window
    sent = recorder(monkeypatch, feed)
    frame.channel.SetSelection(frame.ch_keys.index("4"))
    frame.show_channel()
    arrive(frame, feed, "4", "Bob", "hello")
    frame.record()
    press_enter(monkeypatch, frame, frame.ch_list)          # now on the private conversation with Bob
    assert frame.on_private()
    frame.record()
    assert sent == [(None, "4")] and frame.record_to is None


def test_a_private_recording_is_not_sent_once_the_game_changed_server(window: Any,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    frame, host, feed = window
    sent = recorder(monkeypatch, feed)
    feed.server = "S1"
    arrive(frame, feed, chat.PRIVATE, "Bob", "hi", peer_id=2001)
    frame.nb.ChangeSelection(1)
    frame.refresh_people("id:2001@S1")
    frame.record()
    feed.server = "S2"
    frame.record()
    assert sent == [("cancelled", None)] and "is on server S1" in host.notices[-1]
    assert frame.recording is False and frame.record_to is None
