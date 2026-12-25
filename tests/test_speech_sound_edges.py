# pyright: reportPrivateUsage=false
"""Edges of the speech, sound-list and Sound Silencer code: what a bad value, a slow game, a missing
DLL or an unreadable sound folder does."""

from __future__ import annotations

import threading
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import returning
from gesture_tools import held, listen
from unclefarmer import paths, sounds, speech
from unclefarmer.engine import listening, script


# ---------------------------------------------------------------- sound ID lists
@pytest.mark.parametrize("text", ["9" * 5000, "1-" + "9" * 5000, "1,2," + "7" * 4301, "0" * 5000 + "1" + "0" * 5])
def test_a_huge_run_of_digits_is_out_of_range_in_our_own_words(text: str) -> None:
    with pytest.raises(ValueError) as caught:
        sounds.IdSet.parse(text)
    assert str(caught.value) == "Sound IDs must be between 1 and 99999; ranges must go upwards."


def test_leading_zeros_do_not_count_toward_the_length() -> None:
    assert sounds.IdSet.parse("0000000000000000007").text == "7"
    assert sounds.IdSet.parse("0" * 5000 + "5-00009").text == "5-9"
    with pytest.raises(ValueError):
        sounds.IdSet.parse("0" * 5000)


# ---------------------------------------------------------------- the run's listening list
class ListenBot:
    def __init__(self) -> None:
        self.a = object()


def test_a_bad_request_is_refused_and_does_not_spoil_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []
    def listen(link: object, text: str) -> dict[str, Any]:
        sent.append(text)
        return {"hooked": True}
    monkeypatch.setattr(sounds, "listen", listen)
    b: Any = ListenBot()
    listening.want(b, "farm", "1023")
    with pytest.raises(ValueError):
        listening.want(b, "bad", "abc")
    listening.want(b, "team", "1057")
    listening.want(b, "farm", None)
    assert sent == ["1023", "1023,1057", "1057"]
    assert listening.wanted(b) == "1057"


# ---------------------------------------------------------------- NVDA's DLL
@pytest.fixture
def fresh_speech(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    (tmp_path / "nvdaControllerClient64.dll").write_bytes(b"")
    monkeypatch.setattr(paths, "APP", str(tmp_path))
    monkeypatch.setattr(speech, "_tried", False)
    monkeypatch.setattr(speech, "_dll", None)
    return tmp_path


def test_a_second_thread_waits_for_the_dll_being_loaded(monkeypatch: pytest.MonkeyPatch, fresh_speech: Path) -> None:
    inside, release = threading.Event(), threading.Event()
    library = object()

    class Windll:
        def LoadLibrary(self, path: str) -> object:
            inside.set()
            release.wait(5)
            return library
    monkeypatch.setattr(speech.ctypes, "windll", Windll(), raising=False)
    got: list[object] = []
    first = threading.Thread(target=lambda: got.append(speech._load()))
    first.start()
    assert inside.wait(5)
    second = threading.Thread(target=lambda: got.append(speech._load()))
    second.start()
    second.join(0.3)                    # it has to wait for the first to be done
    release.set()
    first.join(5)
    second.join(5)
    assert got == [library, library]


def test_a_system_without_windll_just_does_not_speak(monkeypatch: pytest.MonkeyPatch, fresh_speech: Path) -> None:
    monkeypatch.delattr(speech.ctypes, "windll", raising=False)
    assert speech.speak("hello") is False
    assert speech._load() is None


# ---------------------------------------------------------------- the script help
def test_the_script_help_says_a_mute_ends_with_the_script_that_set_it() -> None:
    text = " ".join((script.__doc__ or "").split())
    assert "set the game's MUTE filter, in place of the Sound Silencer's list" in text
    assert "until this script ends (finished, Stop or an error): then the Silencer's saved list is put back" in text
    assert "a Before or After farming step's too, at its own end" in text
    assert "until the run ends" not in text
    assert "(stays until changed or the game exits; not put back when the script ends)" in text      # sound_watch


# ---------------------------------------------------------------- no game left: nothing to look at
def test_the_games_that_closed_are_forgotten_when_no_game_is_left(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("wx")
    from test_main_window import Win
    from unclefarmer.gui.mainparts import games as games_part
    w = Win(games=[(1, "", "")], s={"game_speech": "front"})
    w.keep_silent()
    assert w.speech_modes == {1: "front"}
    w.front_said[1] = "off"
    w.games = []                                            # the last game closed
    monkeypatch.setattr(games_part, "agents", returning([]))
    w.poll = types.MethodType(games_part.GamesMixin.poll, w)
    w.poll()
    assert w.speech_modes == {} and w.front_said == {}


# ---------------------------------------------------------------- the Sound Silencer's confirmation
def test_the_main_window_says_the_sound_settings_were_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    wx = pytest.importorskip("wx")
    from test_main_window import Win
    from unclefarmer.gui import main

    class Dialog:
        result = wx.ID_OK
        deferred = False

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def ShowModal(self) -> int:
            return Dialog.result

        def finish(self) -> None:
            pass

        def Destroy(self) -> None:
            pass

        def __bool__(self) -> bool:
            return True
    monkeypatch.setattr(main, "SilencerDialog", Dialog)
    w = Win(games=[(1, "", "")])
    monkeypatch.setattr(w, "silencer_windows", {}, raising=False)
    w.selected_pid = lambda: 1                              # type: ignore[method-assign]
    w.character = lambda pid: ""                            # type: ignore[method-assign]
    w.open_silencer()
    assert w.said == ["Sound settings saved and mute rules applied."]
    Dialog.result = wx.ID_CANCEL
    w.open_silencer()
    assert w.said == ["Sound settings saved and mute rules applied."]


def test_the_main_window_says_the_save_waits_for_the_script(monkeypatch: pytest.MonkeyPatch) -> None:
    """A script is muting this game's sounds: the list is saved, and goes in when the script ends - not "applied"."""
    wx = pytest.importorskip("wx")
    from test_main_window import Win
    from unclefarmer.gui import main

    class Dialog:
        deferred = True

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def ShowModal(self) -> int:
            return Dialog.result

        result = wx.ID_OK

        def finish(self) -> None:
            pass

        def Destroy(self) -> None:
            pass

        def __bool__(self) -> bool:
            return True
    monkeypatch.setattr(main, "SilencerDialog", Dialog)
    w = Win(games=[(1, "", "")])
    monkeypatch.setattr(w, "silencer_windows", {}, raising=False)
    w.selected_pid = lambda: 1                              # type: ignore[method-assign]
    w.character = lambda pid: ""                            # type: ignore[method-assign]
    w.open_silencer()
    assert w.said == ["Sound settings saved. A script is muting this game's sounds: the mute rules are applied when it ends."]
    Dialog.result = wx.ID_CANCEL                            # closed without saving: nothing to say
    w.open_silencer()
    assert len(w.said) == 1


def test_the_main_window_tells_a_game_whose_sounds_a_script_muted_and_could_not_be_put_back(
        monkeypatch: pytest.MonkeyPatch) -> None:
    wx = pytest.importorskip("wx")
    from test_main_window import Win
    def at_once(f: Callable[..., object], *a: object) -> None:
        f(*a)
    monkeypatch.setattr(wx, "CallAfter", at_once)
    w = Win(games=[(1, "", "")])
    w.sound_put_back_failed(1)
    w.sound_restore_failed(1)
    assert w.said == ["The sounds a script muted couldn't be put back on game 1: some may stay silent. Open the Sound "
                      "Silencer and save to try again.",
                      "The saved muted sounds couldn't be applied to game 1: its sounds may still play. Open the Sound "
                      "Silencer to try again."]


# ---------------------------------------------------------------- Ctrl+M on a game that does not answer
class Silent:
    def __init__(self, pid: int, timeout: float = 3) -> None:
        pass

    def __enter__(self) -> "Silent":
        from unclefarmer.link import AgentError
        raise AgentError("timeout")

    def __exit__(self, *exc: object) -> None:
        pass


def test_a_game_that_does_not_answer_is_not_called_a_game_that_is_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("wx")
    from test_main_window import Win
    from unclefarmer.gui.mainparts import results as results_part
    monkeypatch.setattr(results_part, "AgentLink", Silent)
    def at_once(f: Callable[..., object], *a: object) -> None:
        f(*a)
    import wx
    monkeypatch.setattr(wx, "CallAfter", at_once)
    started: list[threading.Thread] = []

    class Thread(threading.Thread):
        def start(self) -> None:
            started.append(self)
    monkeypatch.setattr(results_part.threading, "Thread", Thread)
    w = Win(games=[(1, "", "")])
    w.game_list.selection = 0
    w.set_game_speech(False)
    assert w.said == [] and len(started) == 1               # the window's thread is not held: a worker asks
    started[0].run()
    assert w.said == ["No game answered. Try again in a moment."]
    assert w.silenced == set()                              # nothing was chosen: nothing is remembered


# ---------------------------------------------------------------- the Sound Silencer's lists at the keys
@pytest.fixture
def editor(monkeypatch: pytest.MonkeyPatch):
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import silencer as gui
    app = wx.GetApp() or wx.App(False)
    initial = [dict(id=5, name="Bell", muted=False), dict(id=6, name="", muted=False),
               dict(id=7, name="Rain", muted=True)]
    monkeypatch.setattr(gui.silencer, "load", lambda strict=False: [dict(row) for row in initial])
    parent = wx.Frame(None)
    parent.s = {"sound_silencer": []}  # type: ignore[attr-defined]
    frame = gui.SilencerDialog(parent, 42, "Hero", lambda: None, start_discovery=False)
    yield frame, wx
    if not frame.closed:
        frame.Destroy()
    parent.Destroy()
    app.ProcessPendingEvents()


def test_enter_f2_and_delete_work_the_selected_sound_of_a_list(editor: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, wx = editor
    frame.discovered({5, 6, 7})
    frame.lists[False].SetSelection(0)
    key = held(wx.WXK_RETURN)
    frame.gestures[False].on_key(key)                       # Enter: to the other list
    assert not key.GetSkipped() and frame.ids == {False: [6], True: [5, 7]}
    assert frame.lists[False].GetSelection() == 0           # the next sound is selected now
    asked: list[int] = []
    monkeypatch.setattr(frame, "ask_rename", asked.append)
    frame.gestures[False].on_key(held(wx.WXK_F2))
    assert asked == [6]
    key = held(wx.WXK_DELETE)
    frame.gestures[False].on_key(key)
    assert not key.GetSkipped() and frame.ids == {False: [], True: [5, 7]}
    frame.lists[True].SetSelection(1)
    frame.gestures[True].on_key(held(wx.WXK_DELETE))
    assert frame.ids[True] == [5] and frame.lists[True].GetSelection() == 0


def test_alt_right_and_left_move_a_sound_to_the_list_beside_it_and_it_is_said(
        editor: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    said = listen(monkeypatch).said
    frame, wx = editor
    frame.lists[False].SetSelection(0)
    frame.gestures[False].on_key(held(wx.WXK_RIGHT, alt=True))
    assert frame.ids == {False: [6], True: [5, 7]} and said == ["Bell (5) moved to Muted Sounds"]
    frame.lists[True].SetSelection(0)
    frame.gestures[True].on_key(held(wx.WXK_LEFT, alt=True))
    assert frame.ids == {False: [5, 6], True: [7]} and said[-1] == "Bell (5) moved to Sounds"
    frame.gestures[False].on_key(held(wx.WXK_LEFT, alt=True))            # the first list has nothing on its left
    assert frame.ids == {False: [5, 6], True: [7]}


def test_other_keys_and_an_empty_selection_are_left_to_the_list(editor: Any) -> None:
    frame, wx = editor
    for key in (held(wx.WXK_DOWN), held(wx.WXK_DELETE, ctrl=True), held(wx.WXK_DELETE, alt=True),
                held(wx.WXK_DELETE, shift=True), held(wx.WXK_RETURN, shift=True), held(wx.WXK_F2, shift=True)):
        frame.lists[False].SetSelection(0)
        frame.gestures[False].on_key(key)
        assert key.GetSkipped() and frame.ids[False] == [5, 6]
    frame.lists[False].SetSelection(wx.NOT_FOUND)
    key = held(wx.WXK_RETURN)
    frame.gestures[False].on_key(key)                       # nothing selected: Enter is left alone
    assert key.GetSkipped() and frame.ids[False] == [5, 6]
    key = held(wx.WXK_DELETE)
    frame.gestures[False].on_key(key)                       # Delete is said not to be usable, and does nothing
    assert not key.GetSkipped() and frame.ids[False] == [5, 6]


def test_the_silencer_refuses_every_key_while_it_saves(editor: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    said = listen(monkeypatch).said
    frame, wx = editor
    frame.lists[False].SetSelection(0)
    frame.saving = True                                     # (while saving the lists are disabled too)
    enter = held(wx.WXK_RETURN)
    frame.gestures[False].on_key(enter)                     # Enter is left alone while nothing can be done, as before
    assert enter.GetSkipped() and said == []
    for code, name in ((wx.WXK_F2, "Rename"), (wx.WXK_DELETE, "Remove"), (wx.WXK_RIGHT, "Move to Mute List")):
        key = held(code, alt=code == wx.WXK_RIGHT)
        frame.gestures[False].on_key(key)
        assert not key.GetSkipped() and said[-1] == "%s can't be used now." % name
    assert frame.ids == {False: [5, 6], True: [7]}


# ---------------------------------------------------------------- saving when the game's sounds cannot be listed
def test_the_sounds_already_listed_can_be_saved_when_the_games_sound_files_cannot_be_read(
        editor: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    frame, _wx = editor
    started: list[Any] = []

    class Thread:
        def __init__(self, **kwargs: Any) -> None:
            started.append(kwargs["args"][0])

        def start(self) -> None:
            pass
    monkeypatch.setattr(threading, "Thread", Thread)
    frame.discovered(set())                                 # no folder, or a damaged index
    assert not frame.add_button.IsEnabled()
    frame.move(5)
    frame.remove(6)
    frame.save()
    assert frame.saving
    assert started == [[dict(id=5, name="Bell", muted=True), dict(id=7, name="Rain", muted=True)]]


def test_a_new_id_still_needs_the_games_sound_list(editor: Any) -> None:
    frame, _wx = editor
    frame.discovered(set())
    frame.entry.SetValue("10")
    frame.add()
    assert frame.ids[False] == [5, 6]
