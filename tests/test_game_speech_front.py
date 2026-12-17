"""The games' own speech, per character or for all: "front" lets a game talk only while its window is
in front (players with several games open asked for it), "always" silences it once, and a run leaves
a "front" game's speech to the main window."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

import pytest

from unclefarmer import settings
from unclefarmer.gui.mainparts import gamespeech


def test_a_character_s_own_choice_wins_over_the_app_s() -> None:
    app = {"game_speech": "running"}
    assert settings.game_speech_mode(app, None) == "running"
    assert settings.game_speech_mode(app, {"game_speech": ""}) == "running"
    assert settings.game_speech_mode(app, {"game_speech": "front"}) == "front"
    assert settings.game_speech_mode({"game_speech": "front"}, {"game_speech": "never"}) == "never"
    assert settings.game_speech_mode({"game_speech": "loud"}, {"game_speech": "odd"}) == "running"
    assert settings.PROFILE_DEFAULTS["game_speech"] == ""


class Link:
    sent: list[tuple[int, str]] = []
    answers: dict[int, str] = {}

    def __init__(self, pid: int, timeout: float) -> None:
        self.pid = pid

    def __enter__(self) -> "Link":
        return self

    def __exit__(self, *_a: object) -> None:
        pass

    def send(self, line: str) -> str:
        if line == "speech":
            return Link.answers.get(self.pid, "on")
        Link.sent.append((self.pid, line))
        return line.split()[1]


class Now:
    """A thread that runs at once, so what was sent can be read right after."""

    def __init__(self, target: Callable[..., object], args: tuple[Any, ...] = (), daemon: bool | None = None) -> None:
        self.target, self.args = target, args

    def start(self) -> None:
        self.target(*self.args)

    def join(self, _timeout: float | None = None) -> None:
        pass


class Frame:
    def __init__(self, games: list[tuple[int, str | None]], app: str = "running") -> None:
        self.games = [(pid, profile, None) for pid, profile in games]
        self.s = {"game_speech": app}
        self.silenced: set[int] = set()
        self.destroyed = False

    def __getattr__(self, name: str) -> Any:
        return getattr(gamespeech.GameSpeechMixin, name).__get__(self)


@pytest.fixture(autouse=True)
def wired(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    Link.sent, Link.answers = [], {}
    monkeypatch.setattr(gamespeech, "AgentLink", Link)
    monkeypatch.setattr(gamespeech.threading, "Thread", Now)
    def at_once(f: Callable[..., object], *a: object) -> None:
        f(*a)
    monkeypatch.setattr(gamespeech.wx, "CallAfter", at_once)
    yield


def own(name: str, mode: str) -> None:
    p = settings.load_profile(name)
    p["game_speech"] = mode
    settings.save_profile(name, p)


def front(monkeypatch: pytest.MonkeyPatch, f: Frame, pid: int | None) -> list[tuple[int, str]]:
    Link.sent = []
    monkeypatch.setattr(gamespeech, "foreground_pid", lambda: pid)
    f.follow_front()
    return Link.sent


def test_only_the_game_in_front_talks(monkeypatch: pytest.MonkeyPatch) -> None:
    f = Frame([(1, "Hero"), (2, "Bob"), (3, None)], app="front")
    f.keep_silent()
    assert sorted(front(monkeypatch, f, 1)) == [(1, "speech on"), (2, "speech off"), (3, "speech off")]
    assert front(monkeypatch, f, 1) == []                                   # nothing changed: nothing sent
    assert sorted(front(monkeypatch, f, 2)) == [(1, "speech off"), (2, "speech on")]
    assert sorted(front(monkeypatch, f, 999)) == [(2, "speech off")]       # another program in front: all quiet


def test_a_character_s_own_mode_keeps_its_game_out_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    own("Bob", "never")
    f = Frame([(1, "Hero"), (2, "Bob")], app="front")
    f.keep_silent()
    assert front(monkeypatch, f, 1) == [(1, "speech on")]                  # Bob always talks: left alone
    own("Hero", "running")
    f.keep_silent()                                                         # read again with the game list
    assert front(monkeypatch, f, 2) == []


def test_a_game_that_leaves_front_mode_talks_again(monkeypatch: pytest.MonkeyPatch) -> None:
    own("Hero", "front")
    f = Frame([(1, "Hero"), (2, "Bob")])
    f.keep_silent()
    assert front(monkeypatch, f, 2) == [(1, "speech off")]
    Link.sent = []
    own("Hero", "")
    f.keep_silent()
    assert Link.sent == [(1, "speech on")]


def test_an_always_silent_game_is_silenced_once_and_not_given_speech_back(monkeypatch: pytest.MonkeyPatch) -> None:
    own("Bob", "always")
    f = Frame([(1, "Hero"), (2, "Bob")])
    f.keep_silent()
    f.keep_silent()
    assert Link.sent == [(2, "speech off")] and f.silenced == {2}


def test_an_older_agent_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    Link.answers = {1: "unknown command"}
    f = Frame([(1, "Hero")], app="front")
    f.keep_silent()
    assert front(monkeypatch, f, None) == []


def test_closing_lets_the_games_silenced_for_front_talk(monkeypatch: pytest.MonkeyPatch) -> None:
    f = Frame([(1, "Hero"), (2, "Bob"), (3, "Ann")], app="front")
    f.keep_silent()
    front(monkeypatch, f, 1)
    f.front_busy.add(1)                      # a worker is telling it something just now
    Link.sent = []
    f.speech_back()
    assert sorted(Link.sent) == [(1, "speech on"), (2, "speech on"), (3, "speech on")]
    assert front(monkeypatch, f, 2) == []    # closing: nothing more is sent


def test_a_game_that_didn_t_answer_is_told_again(monkeypatch: pytest.MonkeyPatch) -> None:
    f = Frame([(1, "Hero"), (2, "Bob")], app="front")
    f.keep_silent()

    class Busy(Link):
        def __enter__(self) -> "Link":
            if self.pid == 2:
                raise OSError("timed out")
            return self
    monkeypatch.setattr(gamespeech, "AgentLink", Busy)
    assert front(monkeypatch, f, 1) == [(1, "speech on")]
    monkeypatch.setattr(gamespeech, "AgentLink", Link)
    assert front(monkeypatch, f, 1) == [(2, "speech off")]   # told again at the next look


def test_an_always_silent_game_that_did_not_answer_is_silenced_again(monkeypatch: pytest.MonkeyPatch) -> None:
    own("Bob", "always")
    f = Frame([(2, "Bob")])

    class Busy(Link):
        def __enter__(self) -> "Link":
            raise OSError("timed out")
    monkeypatch.setattr(gamespeech, "AgentLink", Busy)
    f.keep_silent()
    assert f.silenced == set() and f.always_muted == set()          # not told: not noted as done
    monkeypatch.setattr(gamespeech, "AgentLink", Link)
    f.keep_silent()
    assert Link.sent == [(2, "speech off")] and f.silenced == {2} and f.always_muted == {2}
    f.keep_silent()
    assert Link.sent == [(2, "speech off")]                          # and then once, as before


def test_a_game_that_never_answers_is_not_asked_for_ever(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.mainparts.base import TELL_TRIES
    own("Bob", "always")
    f = Frame([(2, "Bob")])
    asked: list[int] = []

    class Never(Link):
        def __enter__(self) -> "Link":
            asked.append(self.pid)
            raise OSError("timed out")
    monkeypatch.setattr(gamespeech, "AgentLink", Never)
    for _ in range(TELL_TRIES + 6):
        f.keep_silent()
    assert len(asked) == TELL_TRIES


def test_a_game_that_did_not_hear_it_may_talk_again_is_told_again(monkeypatch: pytest.MonkeyPatch) -> None:
    own("Bob", "always")
    f = Frame([(2, "Bob")])
    f.keep_silent()
    own("Bob", "never")

    class Busy(Link):
        def __enter__(self) -> "Link":
            raise OSError("timed out")
    monkeypatch.setattr(gamespeech, "AgentLink", Busy)
    f.keep_silent()                                                  # "speech on" is lost
    assert f.speech_owed == {2}                                      # owed: told again at the next look
    monkeypatch.setattr(gamespeech, "AgentLink", Link)
    Link.sent = []
    f.keep_silent()
    assert Link.sent == [(2, "speech on")] and f.always_muted == set()


def test_a_run_leaves_a_front_game_s_speech_to_the_window(tmp_path: Path) -> None:
    from unclefarmer.engine import runner
    run = cast(Any, runner.Run.__new__(runner.Run))
    assert runner.Run.speech_mode_for(run, {"game_speech": "running"}, {"game_speech": "front"}) == "front"
    assert run.speech_mode == "front"
    assert runner.Run.speech_mode_for(run, {"game_speech": "always"}, {}) == "always"


# ---------------------------------------------------------------- leaving "always"
class Window(Frame):
    """A Frame with runs, as the main window has them, and the player's own choice (results part)."""

    def __init__(self, games: list[tuple[int, str | None]], app: str = "running") -> None:
        super().__init__(games, app)
        self.runs: dict[int, Any] = {}

    def choose(self, pid: int, want: str) -> None:
        from unclefarmer.gui.mainparts import results
        results.ResultsMixin.speech_chosen(cast(Any, self), pid, want)


def test_a_game_muted_for_always_talks_again_when_the_mode_changes() -> None:
    own("Bob", "always")
    f = Window([(1, "Hero"), (2, "Bob")])
    f.keep_silent()
    assert Link.sent == [(2, "speech off")]
    Link.sent = []
    own("Bob", "never")
    f.keep_silent()
    f.keep_silent()
    assert Link.sent == [(2, "speech on")] and f.silenced == set()      # told once


def test_always_mutes_a_game_again_when_it_comes_back() -> None:
    own("Bob", "always")
    f = Window([(2, "Bob")])
    f.keep_silent()
    own("Bob", "never")
    f.keep_silent()
    own("Bob", "always")
    f.keep_silent()
    assert Link.sent == [(2, "speech off"), (2, "speech on"), (2, "speech off")]


def test_the_app_setting_going_from_always_to_never_gives_every_game_its_speech_back() -> None:
    f = Window([(1, "Hero"), (2, "Bob")], app="always")
    f.keep_silent()
    assert sorted(Link.sent) == [(1, "speech off"), (2, "speech off")]
    Link.sent = []
    f.s["game_speech"] = "never"
    f.keep_silent()
    assert sorted(Link.sent) == [(1, "speech on"), (2, "speech on")]


def test_a_run_still_going_keeps_the_game_quiet_until_it_ends() -> None:
    own("Bob", "always")
    f = Window([(2, "Bob")])
    f.keep_silent()
    Link.sent = []
    own("Bob", "running")
    f.runs = {2: object()}
    f.keep_silent()
    assert Link.sent == []                       # "while a bot runs": the bot runs
    f.runs = {}
    f.keep_silent()
    assert Link.sent == [(2, "speech on")]       # and talks once it is over


def test_a_game_the_player_muted_by_hand_stays_muted_when_always_ends() -> None:
    own("Bob", "always")
    f = Window([(2, "Bob")])
    f.keep_silent()
    f.choose(2, "off")                           # Ctrl+M, or a `mute` message
    Link.sent = []
    own("Bob", "never")
    f.keep_silent()
    assert Link.sent == []


def test_a_game_the_player_unmuted_by_hand_is_not_told_again() -> None:
    own("Bob", "always")
    f = Window([(2, "Bob")])
    f.keep_silent()
    f.choose(2, "on")
    Link.sent = []
    own("Bob", "never")
    f.keep_silent()
    own("Bob", "always")
    f.keep_silent()
    assert Link.sent == []                       # "always" doesn't overrule the player's choice either


def test_a_game_going_from_always_to_front_is_left_to_the_window_in_front(monkeypatch: pytest.MonkeyPatch) -> None:
    own("Bob", "always")
    f = Window([(1, "Hero"), (2, "Bob")])
    f.keep_silent()
    Link.sent = []
    own("Bob", "front")
    f.keep_silent()
    assert Link.sent == []                       # not given its speech back whatever window is in front
    assert front(monkeypatch, f, 1) == [(2, "speech off")]
    assert front(monkeypatch, f, 2) == [(2, "speech on")]


def test_a_game_that_never_was_muted_for_always_is_not_told_to_talk() -> None:
    f = Window([(1, "Hero")], app="running")
    f.keep_silent()
    own("Hero", "never")
    f.keep_silent()
    assert Link.sent == []


def test_an_older_agent_is_not_told_to_talk_again(monkeypatch: pytest.MonkeyPatch) -> None:
    Link.answers = {2: "unknown command"}
    own("Bob", "always")
    f = Window([(2, "Bob")])
    f.keep_silent()
    own("Bob", "never")
    f.keep_silent()
    assert Link.sent == []                       # it can't take a speech command: left alone


# ---------------------------------------------------------------- a game left silent by a closed app
def test_a_game_left_silent_by_an_app_that_was_closed_talks_again() -> None:
    Link.answers = {1: "off", 2: "on"}
    f = Window([(1, "Hero"), (2, "Bob")])
    f.keep_silent()
    assert Link.sent == [(1, "speech on")]       # only the silent one is told
    Link.answers = {1: "off"}                    # (the stand-in link keeps its answer: the game is told once)
    Link.sent = []
    f.keep_silent()
    f.keep_silent()
    assert Link.sent == []


def test_a_game_left_silent_is_left_alone_when_its_mode_wants_it_quiet() -> None:
    own("Bob", "always")
    own("Ann", "front")
    Link.answers = {1: "off", 2: "off", 3: "off"}
    f = Window([(1, "Hero"), (2, "Bob"), (3, "Ann")], app="never")
    f.keep_silent()
    assert sorted(Link.sent) == [(1, "speech on"), (2, "speech off")]      # "always" mutes it again; "front" is for its window


def test_a_game_the_player_muted_by_hand_is_not_given_its_speech_before_the_first_look() -> None:
    Link.answers = {1: "off"}
    f = Window([(1, "Hero")])
    f.choose(1, "off")                           # Ctrl+M before the app looked at this game
    f.keep_silent()
    assert Link.sent == []


def test_a_game_that_does_not_answer_is_looked_at_again_and_an_older_agent_is_not() -> None:
    Link.answers = {1: "off", 2: "unknown command"}
    f = Window([(1, "Hero"), (2, "Bob")])

    class Busy(Link):
        def __enter__(self) -> "Link":
            raise OSError("timed out")
    saved = gamespeech.AgentLink
    gamespeech.AgentLink = Busy
    try:
        f.keep_silent()
    finally:
        gamespeech.AgentLink = saved
    assert Link.sent == []
    f.keep_silent()
    f.keep_silent()
    assert Link.sent == [(1, "speech on")]       # once it answered; the older agent was only asked


def test_a_game_a_run_holds_is_not_given_its_speech() -> None:
    Link.answers = {1: "off"}
    f = Window([(1, "Hero")])
    f.runs[1] = object()
    f.keep_silent()
    f.keep_silent()
    assert Link.sent == []


def test_a_run_that_mutes_the_game_while_it_is_looked_at_keeps_it_quiet() -> None:
    class Starting(Link):
        window: Window

        def send(self, line: str) -> str:
            if line == "speech":
                Starting.window.runs[self.pid] = object()      # the run starts and mutes the game just now
                return "off"
            return super().send(line)

    f = Window([(1, "Hero")])
    Starting.window = f
    saved = gamespeech.AgentLink
    gamespeech.AgentLink = Starting
    try:
        f.keep_silent()
    finally:
        gamespeech.AgentLink = saved
    assert Link.sent == []


# ---------------------------------------------------------------- a game that didn't take the command
class Sick(Link):
    """A game that doesn't answer for the pids in `Sick.down`."""

    down: set[int] = set()

    def __enter__(self) -> "Link":
        if self.pid in Sick.down:
            raise OSError("timed out")
        return self


def test_an_always_game_that_did_not_answer_is_silenced_at_the_next_look(monkeypatch: pytest.MonkeyPatch) -> None:
    own("Bob", "always")
    f = Window([(2, "Bob")])
    Sick.down = {2}
    monkeypatch.setattr(gamespeech, "AgentLink", Sick)
    f.keep_silent()
    assert Link.sent == [] and f.silenced == set() and f.always_muted == set()     # nothing was done, nothing is noted
    Sick.down = set()
    f.keep_silent()
    assert Link.sent == [(2, "speech off")] and f.silenced == {2}
    f.keep_silent()
    assert Link.sent == [(2, "speech off")]                                       # and then once only


def test_an_always_game_whose_sound_is_not_loaded_yet_is_asked_again() -> None:
    own("Bob", "always")
    f = Window([(2, "Bob")])
    Link.answers = {2: "unknown"}                                                  # the agent can't tell yet
    f.keep_silent()
    assert Link.sent == [] and f.silenced == set()
    Link.answers = {}
    f.keep_silent()
    assert Link.sent == [(2, "speech off")] and f.silenced == {2}


def test_a_front_game_whose_sound_is_not_loaded_yet_is_not_noted_as_told(monkeypatch: pytest.MonkeyPatch) -> None:
    f = Window([(1, "Hero")], app="front")
    f.keep_silent()
    Link.answers = {1: "unknown"}
    assert front(monkeypatch, f, None) == [] and f.front_said == {}
    Link.answers = {}
    assert front(monkeypatch, f, None) == [(1, "speech off")] and f.front_said == {1: "off"}


def test_a_game_that_did_not_take_talk_again_is_told_again(monkeypatch: pytest.MonkeyPatch) -> None:
    own("Bob", "always")
    f = Window([(2, "Bob")])
    f.keep_silent()
    own("Bob", "never")
    Sick.down = {2}
    monkeypatch.setattr(gamespeech, "AgentLink", Sick)
    Link.sent = []
    f.keep_silent()
    assert Link.sent == []
    Sick.down = set()
    f.keep_silent()
    assert Link.sent == [(2, "speech on")]
    f.keep_silent()
    assert Link.sent == [(2, "speech on")]                                         # once it took it, no more


def test_a_player_choice_after_a_failed_talk_again_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    own("Bob", "always")
    f = Window([(2, "Bob")])
    f.keep_silent()
    own("Bob", "never")
    Sick.down = {2}
    monkeypatch.setattr(gamespeech, "AgentLink", Sick)
    f.keep_silent()
    f.choose(2, "off")                                    # Ctrl+M while it was not answering
    Sick.down = set()
    Link.sent = []
    f.keep_silent()
    assert Link.sent == []


def test_a_new_game_with_the_pid_of_a_closed_one_is_silenced_again() -> None:
    own("Bob", "always")
    f = Window([(2, "Bob")])
    f.keep_silent()
    assert Link.sent == [(2, "speech off")]
    f.forget_games(set())                                  # the game closed
    f.keep_silent()
    assert Link.sent == [(2, "speech off"), (2, "speech off")]
    f.forget_games({2})                                    # still there: kept
    f.keep_silent()
    assert Link.sent == [(2, "speech off"), (2, "speech off")]


def test_forgetting_closed_games_keeps_the_voice_and_key_notes_of_open_ones() -> None:
    f = Window([(1, "Hero")])
    f.silenced, f.voice_fixed, f.keys_allowed = {1, 2}, {1: False, 2: False}, {1: False, 2: True}  # type: ignore[attr-defined]
    f.forget_games({1})
    assert f.silenced == {1} and f.voice_fixed == {1: False} and f.keys_allowed == {1: False}      # type: ignore[attr-defined]


class Talk:
    """The part of the main window that Ctrl+M and Ctrl+U use."""

    def __init__(self, games: list[tuple[int, str | None, None]]) -> None:
        self.games = games
        self.runs: dict[int, Any] = {}
        self.silenced: set[int] = set()
        self.said: list[str] = []
        self.destroyed = False

    def _speech_work(self, games: list[Any], want: str, every: bool) -> None:
        from unclefarmer.gui.mainparts import results
        results.ResultsMixin._speech_work(cast(Any, self), games, want, every)  # pyright: ignore[reportPrivateUsage]

    def _speech_set(self, games: list[Any], want: str, every: bool, answers: list[tuple[int, str]]) -> None:
        from unclefarmer.gui.mainparts import results
        results.ResultsMixin._speech_set(cast(Any, self), games, want, every, answers)  # pyright: ignore[reportPrivateUsage]

    def selected_index(self) -> int | None:
        return 0

    def say(self, text: str, *_a: Any, **_k: Any) -> None:
        self.said.append(text)

    def speech_chosen(self, pid: int, want: str) -> None:
        pass


def test_muting_a_game_whose_sound_is_not_loaded_yet_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.mainparts import results

    class Now:
        def __init__(self, target: Any, args: tuple[Any, ...] = (), daemon: bool | None = None) -> None:
            self.target, self.args = target, args

        def start(self) -> None:
            self.target(*self.args)
    monkeypatch.setattr(results.threading, "Thread", Now)       # the games are asked on a worker: here, at once
    def at_once(f: Any, *a: object) -> None:
        f(*a)
    monkeypatch.setattr(results.wx, "CallAfter", at_once)
    monkeypatch.setattr(results, "AgentLink", Link)
    Link.answers = {7: "unknown"}
    t = Talk([(7, None, None)])
    results.ResultsMixin.set_game_speech(cast(Any, t), False)
    assert t.said == ["The game's sound isn't ready yet. Try again in a moment."]
    Link.answers = {7: "unknown command"}
    t.said = []
    results.ResultsMixin.set_game_speech(cast(Any, t), False)
    assert t.said == ["This game started with an older agent. Restart it to mute it."]


class Switches:
    """What keep_voice_fix and keep_other_keys need of the window."""

    def __init__(self) -> None:
        self.games = [(5, None, None)]
        self.s: dict[str, Any] = {"fix_voice": False, "other_keys": False}
        self.voice_fixed: dict[int, bool] = {}
        self.keys_allowed: dict[int, bool] = {}


@pytest.mark.parametrize("keep, setting, notes", [("keep_voice_fix", "fix_voice", "voice_fixed"),
                                                  ("keep_other_keys", "other_keys", "keys_allowed")])
def test_a_game_that_did_not_answer_a_switch_is_told_again(monkeypatch: pytest.MonkeyPatch, keep: str, setting: str,
                                                           notes: str) -> None:
    from unclefarmer.gui.mainparts import results
    sent: list[str] = []

    class Game(Sick):
        def send(self, line: str) -> str:
            sent.append(line)
            return "ok"

    monkeypatch.setattr(results, "AgentLink", Game)
    monkeypatch.setattr(results.threading, "Thread", Now)
    w = Switches()
    Sick.down = {5}
    getattr(results.ResultsMixin, keep)(cast(Any, w))
    assert sent == [] and getattr(w, notes) == {}                      # not told: no note, as at the start (the game has it on)
    Sick.down = set()
    getattr(results.ResultsMixin, keep)(cast(Any, w))
    assert len(sent) == 1 and getattr(w, notes) == {5: False}
    getattr(results.ResultsMixin, keep)(cast(Any, w))
    assert len(sent) == 1


# ---------------------------------------------------------------- giving up, and a pid that comes round again
def test_a_game_whose_sound_loads_late_is_silenced_however_long_it_takes() -> None:
    from unclefarmer.gui.mainparts.base import TELL_TRIES
    own("Bob", "always")
    f = Window([(2, "Bob")])
    Link.answers = {2: "unknown"}
    for _ in range(TELL_TRIES * 3):
        f.keep_silent()                                    # far more looks than the tries a silent game gets
        assert f.silenced == set() and f.always_muted == set()
    Link.answers = {}                                      # the sound loaded at last
    f.keep_silent()
    assert Link.sent == [(2, "speech off")] and f.silenced == {2}


def test_a_game_that_never_answers_is_asked_again_after_a_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.mainparts.base import TELL_TRIES
    own("Bob", "always")
    f = Window([(2, "Bob")])
    now = [1000.0]
    monkeypatch.setattr(gamespeech.time, "monotonic", lambda: now[0])
    Sick.down = {2}
    monkeypatch.setattr(gamespeech, "AgentLink", Sick)
    for _ in range(TELL_TRIES + 3):
        f.keep_silent()
    assert f.silenced == set() and f.always_muted == set()           # giving up undid the notes
    Sick.down = set()
    f.keep_silent()
    assert Link.sent == []                                            # still resting
    now[0] += gamespeech.GIVE_UP_FOR + 1
    f.keep_silent()
    assert Link.sent == [(2, "speech off")] and f.silenced == {2}


def test_a_game_that_never_took_talk_again_is_asked_again_after_a_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.mainparts.base import TELL_TRIES
    own("Bob", "always")
    f = Window([(2, "Bob")])
    f.keep_silent()
    own("Bob", "never")
    now = [1000.0]
    monkeypatch.setattr(gamespeech.time, "monotonic", lambda: now[0])
    Sick.down = {2}
    monkeypatch.setattr(gamespeech, "AgentLink", Sick)
    Link.sent = []
    for _ in range(TELL_TRIES + 3):
        f.keep_silent()
    Sick.down = set()
    f.keep_silent()
    assert Link.sent == []
    now[0] += gamespeech.GIVE_UP_FOR + 1
    f.keep_silent()
    assert Link.sent == [(2, "speech on")]


def test_a_new_game_with_the_pid_of_a_game_that_failed_is_told_from_a_clean_count(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.mainparts.base import TELL_TRIES, tell_failed
    f = Window([(2, "Bob")])
    for _ in range(TELL_TRIES - 1):
        tell_failed(f, "voice", 2)
        tell_failed(f, "keys", 2)
        tell_failed(f, "speech", 2)
    tell_failed(f, "voice", 7)
    f.forget_games({7})                                               # game 2 closed
    assert list(f.__dict__["tell_failures"]) == [("voice", 7)]
    assert tell_failed(f, "voice", 2) and tell_failed(f, "keys", 2) and tell_failed(f, "speech", 2)


def test_forgetting_a_closed_game_forgets_its_pause() -> None:
    f = Window([(2, "Bob")])
    f.speech_state()
    f.speech_pause.update({2: 5e9, 3: 5e9})                           # type: ignore[attr-defined]
    f.forget_games({3})
    assert f.speech_pause == {3: 5e9}                                 # type: ignore[attr-defined]
