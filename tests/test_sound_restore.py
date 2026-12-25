"""Saved rules are restored once per game. A game a script is muting is left to the script until that script ends
(the end puts the saved list back); one whose put back failed is given the list again."""
from typing import Any

import pytest

from unclefarmer import settings, silencer, soundrestore
from unclefarmer.link import AgentError


def test_restore_on_new_game_and_configuration_change(monkeypatch: Any) -> None:
    config = {"sound_silencer": [{"id": 101, "name": "Step", "muted": True}]}
    calls: list[int] = []

    class Thread:
        def __init__(self, target: Any, **kwargs: Any): self.target = target
        def start(self) -> None: self.target()

    class Link:
        def __init__(self, pid: int, **kwargs: Any): self.pid = pid
        def __enter__(self) -> "Link": return self
        def __exit__(self, *args: Any) -> None: pass

    monkeypatch.setattr(soundrestore.threading, "Thread", Thread)
    monkeypatch.setattr(soundrestore.settings, "load_app", lambda: config)
    monkeypatch.setattr(soundrestore, "AgentLink", Link)
    def apply(link: Link) -> None:
        calls.append(link.pid)
    monkeypatch.setattr(soundrestore.silencer, "apply_saved", apply)
    restore = soundrestore.SoundRestore()
    restore.sync([1])
    restore.sync([1])
    assert calls == [1]
    restore.sync([1, 2])
    assert calls == [1, 2]
    config["sound_silencer"][0]["muted"] = False
    restore.sync([1, 2])
    assert calls == [1, 2, 1, 2]
    restore.close()
    restore.sync([3])
    assert calls == [1, 2, 1, 2]


def test_corrupt_configuration_does_not_unmute(monkeypatch: Any) -> None:
    class Thread:
        def __init__(self, target: Any, **kwargs: Any): self.target = target
        def start(self) -> None: self.target()
    monkeypatch.setattr(soundrestore.threading, "Thread", Thread)
    def forbidden(*args: Any, **kwargs: Any) -> None: raise AssertionError("must not touch audio")
    monkeypatch.setattr(soundrestore, "AgentLink", forbidden)
    restore = soundrestore.SoundRestore()
    for config in ({"sound_silencer": "bad"}, {"sound_silencer": [{"id": -1}]}):
        monkeypatch.setattr(soundrestore.settings, "load_app", lambda: config)
        restore.sync([1])
        assert not restore.lock.locked()


class Now:
    """A thread that runs its work at once, in the test's own thread."""
    def __init__(self, target: Any, **kwargs: Any) -> None: self.target = target
    def start(self) -> None: self.target()


class Game:
    """What a connection to a game gives: the commands it was sent are kept in `sent`, by game number."""
    sent: list[tuple[int, str]] = []

    def __init__(self, pid: int, **kwargs: Any) -> None: self.pid = pid
    def __enter__(self) -> "Game": return self
    def __exit__(self, *args: Any) -> None: pass
    def json(self, line: str) -> Any:
        Game.sent.append((self.pid, line))
        return dict(hooked=True, reason="", watch="off", mute=line.split(" ", 1)[-1], observed=0, dropped=0,
                    live_muted=0, unsupported=0)


@pytest.fixture
def games(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, str]]:
    """The restore on real saved settings, its worker run at once, its connections to games kept in a list."""
    Game.sent = []
    monkeypatch.setattr(soundrestore.threading, "Thread", Now)
    monkeypatch.setattr(soundrestore, "AgentLink", Game)
    return Game.sent


def keep(*rows: tuple[int, bool]) -> None:
    settings.update_app({"sound_silencer": [dict(id=i, name="", muted=m) for i, m in rows]})


class Refusing:
    """A link whose game answers every request with an error (no link failure: it answered)."""
    def __init__(self, pid: int) -> None: self.pid = pid
    def json(self, line: str) -> Any: raise AgentError("no sound")


def stale(pid: int) -> None:
    """A script held this game and its put back failed."""
    silencer.script_takes(pid)
    with pytest.raises(AgentError):
        silencer.put_back(Refusing(pid))
    assert silencer.needs_putting_back(pid)


def test_a_game_with_no_list_saved_is_looked_at_once_and_quietly(games: list[tuple[int, str]]) -> None:
    """A run cut off in the middle of a script (the app killed) may leave a game muted: with no list saved the game
    is told "off" once, which hooks nothing in a game that never used the Silencer."""
    told: list[int] = []
    restore = soundrestore.SoundRestore(told.append, told.append)
    restore.sync([1])
    restore.sync([1])
    assert games == [(1, "soundmute off")] and restore.applied == {1: "off"}
    restore.sync([1, 2])
    assert games == [(1, "soundmute off"), (2, "soundmute off")]            # a new game is looked at too, once
    assert told == [] and restore.retry == {} and restore.failures == {}


def test_a_slow_game_with_no_list_saved_is_asked_again_and_one_that_never_answers_is_let_be(
        games: list[tuple[int, str]], monkeypatch: pytest.MonkeyPatch) -> None:
    """The look may fail because the game was only slow (asked again, a few times, as for any list), or because
    its agent is old (let be after those tries); a look is never told to the player."""
    now = [100.0]
    monkeypatch.setattr(soundrestore.time, "monotonic", lambda: now[0])
    answers = Game.json
    asked: list[int] = []
    slow = {1}                                          # the games that don't answer, for now

    def json(self: Game, line: str) -> Any:
        asked.append(self.pid)
        if self.pid in slow:
            raise AgentError("busy")
        return answers(self, line)
    monkeypatch.setattr(Game, "json", json)
    told: list[int] = []
    restore = soundrestore.SoundRestore(told.append, told.append)
    restore.sync([1, 2])
    assert games == [(2, "soundmute off")] and restore.failures == {1: 1} and 1 not in restore.applied
    restore.sync([1, 2])                                # the next pass, too soon: not asked again
    assert asked == [1, 2]
    now[0] += 6
    slow.clear()                                        # the game is there now
    restore.sync([1, 2])
    assert games == [(2, "soundmute off"), (1, "soundmute off")]
    assert restore.applied == {1: "off", 2: "off"} and restore.failures == {} and restore.retry == {}
    slow.add(3)                                         # an old agent: never answers
    asked.clear()
    for _ in range(soundrestore.TELL_AFTER + 3):
        restore.sync([1, 2, 3])
        now[0] += 6
    assert asked == [3] * soundrestore.TELL_AFTER       # the same few tries as any list, then let be
    assert restore.applied[3] == "off" and restore.failures == {} and restore.retry == {}
    assert told == []                                   # a look is never told to the player
    keep((101, True))                                   # a list saved later is another matter: it is tried and told
    restore.sync([3])
    assert restore.failures == {3: 1} and told == []


def test_a_game_a_script_holds_is_left_alone_and_gets_the_list_when_it_is_over(games: list[tuple[int, str]]) -> None:
    keep((101, True))
    silencer.script_takes(1)
    restore = soundrestore.SoundRestore()
    restore.sync([1])
    assert games == [] and restore.applied == {}
    keep((102, True))                                       # the player saved another list meanwhile
    restore.sync([1])
    assert games == []
    silencer.settled(1)                                     # the script's end, which put the list back by itself
    restore.sync([1])
    assert games == [(1, "soundmute 102")]


def test_two_games_are_independent(games: list[tuple[int, str]]) -> None:
    keep((101, True))
    silencer.script_takes(1)
    restore = soundrestore.SoundRestore()
    restore.sync([1, 2])
    assert games == [(2, "soundmute 101")]
    silencer.settled(1)
    restore.sync([1, 2])
    assert games == [(2, "soundmute 101"), (1, "soundmute 101")]


def test_a_game_whose_turn_is_taken_does_not_hold_up_the_others(games: list[tuple[int, str]]) -> None:
    keep((101, True))
    restore = soundrestore.SoundRestore()
    with silencer.game_turn(1):                             # a send to game 1 is under way (a frozen game)
        restore.sync([1, 2])
    assert games == [(2, "soundmute 101")] and 1 not in restore.applied
    restore.sync([1, 2])                                    # the next pass (3 seconds on) gets to it
    assert games == [(2, "soundmute 101"), (1, "soundmute 101")]


def test_a_stale_game_is_given_the_list_again_even_when_it_was_noted_as_applied(games: list[tuple[int, str]]) -> None:
    keep((101, True))
    restore = soundrestore.SoundRestore()
    restore.sync([1])
    assert games == [(1, "soundmute 101")]
    stale(1)                                                # a script muted it and its put back failed
    restore.sync([1])
    assert games == [(1, "soundmute 101")] * 2 and not silencer.needs_putting_back(1)
    restore.sync([1])
    assert len(games) == 2                                  # settled: back to once


def test_a_stale_game_without_a_saved_list_is_unmuted(games: list[tuple[int, str]]) -> None:
    stale(1)
    soundrestore.SoundRestore().sync([1])
    assert games == [(1, "soundmute off")] and not silencer.needs_putting_back(1)


def test_a_stale_game_is_told_after_a_few_tries_in_the_words_for_a_script(monkeypatch: pytest.MonkeyPatch,
                                                                          games: list[tuple[int, str]]) -> None:
    keep((101, True))
    now = [100.0]
    monkeypatch.setattr(soundrestore.time, "monotonic", lambda: now[0])
    stale(4)
    said: list[tuple[str, int]] = []
    restore = soundrestore.SoundRestore(lambda pid: said.append(("restore", pid)), lambda pid: said.append(("put back", pid)))
    def refuse(link: Any) -> None:
        raise AgentError("no sound hook")
    monkeypatch.setattr(soundrestore.silencer, "apply_saved", refuse)
    for _ in range(soundrestore.TELL_AFTER + 2):
        restore.sync([4])
        now[0] += 6
    assert said == [("put back", 4)]                        # said once, and not as a list that couldn't be applied
    assert silencer.needs_putting_back(4)


def test_a_stale_game_is_told_with_the_ordinary_words_when_no_others_are_given(monkeypatch: pytest.MonkeyPatch,
                                                                              games: list[tuple[int, str]]) -> None:
    keep((101, True))
    now = [100.0]
    monkeypatch.setattr(soundrestore.time, "monotonic", lambda: now[0])
    stale(4)
    said: list[int] = []
    restore = soundrestore.SoundRestore(said.append)

    def refuse(link: Any) -> None:
        raise AgentError("x")
    monkeypatch.setattr(soundrestore.silencer, "apply_saved", refuse)
    for _ in range(soundrestore.TELL_AFTER + 1):
        restore.sync([4])
        now[0] += 6
    assert said == [4]


def test_a_stale_game_with_an_invalid_saved_list_is_still_tried_and_told(monkeypatch: pytest.MonkeyPatch,
                                                                         games: list[tuple[int, str]]) -> None:
    """The list that can't be used (edited by hand) is what the game waits for: said, not forgotten."""
    now = [100.0]
    monkeypatch.setattr(soundrestore.time, "monotonic", lambda: now[0])
    stale(4)
    settings.update_app({"sound_silencer": "bad"})
    said: list[int] = []
    restore = soundrestore.SoundRestore(None, said.append)
    for _ in range(soundrestore.TELL_AFTER + 1):
        restore.sync([4])
        now[0] += 6
    assert said == [4] and games == []                      # nothing was sent: what is saved is not a list
    settings.update_app({"sound_silencer": [dict(id=101, name="", muted=True)]})     # corrected: it takes it
    restore.retry.clear()
    restore.sync([4])
    assert games == [(4, "soundmute 101")] and not silencer.needs_putting_back(4)


def test_a_stale_game_that_is_only_missing_from_one_list_is_kept_while_its_process_lives(
        monkeypatch: pytest.MonkeyPatch, games: list[tuple[int, str]]) -> None:
    keep((101, True))
    stale(4)
    alive = [True]

    def running(pid: int) -> bool:
        return alive[0]
    monkeypatch.setattr(soundrestore, "_alive", running)
    restore = soundrestore.SoundRestore()
    restore.sync([5])                                       # game 4 was slow to answer: not in this list
    assert silencer.needs_putting_back(4)
    alive[0] = False                                        # its process is gone
    restore.sync([5])
    assert not silencer.needs_putting_back(4) and silencer.stale_games() == []


def test_a_game_held_by_a_script_is_never_forgotten_by_the_restore(monkeypatch: pytest.MonkeyPatch,
                                                                   games: list[tuple[int, str]]) -> None:
    keep((101, True))
    silencer.script_takes(4)

    def gone(pid: int) -> bool:
        return False
    monkeypatch.setattr(soundrestore, "_alive", gone)
    soundrestore.SoundRestore().sync([5])
    assert silencer.script_holds(4)                         # the script's end lets it go


def test_an_unhooked_game_stays_stale_until_it_hooks(monkeypatch: pytest.MonkeyPatch,
                                                     games: list[tuple[int, str]]) -> None:
    keep((101, True))
    now = [100.0]
    monkeypatch.setattr(soundrestore.time, "monotonic", lambda: now[0])
    stale(4)
    hooked = [False]

    def answer(self: Game, line: str) -> Any:
        return dict(hooked=hooked[0], reason="not yet", watch="off", mute="101", observed=0, dropped=0,
                    live_muted=0, unsupported=0)
    monkeypatch.setattr(Game, "json", answer)
    restore = soundrestore.SoundRestore()
    restore.sync([4])
    assert silencer.needs_putting_back(4) and restore.failures == {4: 1}
    hooked[0] = True
    now[0] += 6
    restore.sync([4])
    assert not silencer.needs_putting_back(4) and restore.failures == {}


def test_a_failed_read_of_the_saved_list_is_not_noted_as_applied(monkeypatch: Any, tmp_path: Any) -> None:
    from unclefarmer import settings, silencer
    sent: list[str] = []

    class Thread:
        def __init__(self, target: Any, **kwargs: Any): self.target = target
        def start(self) -> None: self.target()

    class Link:
        def __init__(self, pid: int, **kwargs: Any): pass
        def __enter__(self) -> "Link": return self
        def __exit__(self, *args: Any) -> None: pass
        def json(self, line: str) -> Any:
            sent.append(line)
            return dict(hooked=True, reason="", watch="off", mute=line.split(" ", 1)[-1], observed=0, dropped=0,
                        live_muted=0, unsupported=0)

    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings.paths, "SETTINGS", str(path))
    silencer.save([{"id": 101, "name": "Step", "muted": True}], Link(1))
    sent.clear()
    monkeypatch.setattr(soundrestore.threading, "Thread", Thread)
    monkeypatch.setattr(soundrestore, "AgentLink", Link)
    real_read = settings.json.read
    busy = {"now": False}

    def read(p: str) -> Any:
        if busy["now"] and p == str(path):
            raise PermissionError("in use")
        return real_read(p)
    monkeypatch.setattr(settings.json, "read", read)
    real_load = silencer.load

    def load(*args: Any, **kwargs: Any) -> Any:
        busy["now"] = True              # the first reading (by the restorer) worked, this one meets another process
        try:
            return real_load(*args, **kwargs)
        finally:
            busy["now"] = False
    monkeypatch.setattr(silencer, "load", load)
    restore = soundrestore.SoundRestore()
    restore.sync([1])
    assert sent == [] and restore.applied == {}              # not "everything unmuted" and not noted as done
    monkeypatch.setattr(silencer, "load", real_load)
    restore.retry.clear()
    restore.sync([1])
    assert sent == ["soundmute 101"] and restore.applied == {1: "101"}


def test_a_game_whose_list_cannot_be_applied_is_told_once_after_a_few_tries(monkeypatch: Any) -> None:
    config = {"sound_silencer": [{"id": 101, "name": "Step", "muted": True}]}

    class Thread:
        def __init__(self, target: Any, **kwargs: Any): self.target = target
        def start(self) -> None: self.target()

    class Link:
        def __init__(self, pid: int, **kwargs: Any): pass
        def __enter__(self) -> "Link": return self
        def __exit__(self, *args: Any) -> None: pass

    now = [100.0]
    monkeypatch.setattr(soundrestore.threading, "Thread", Thread)
    monkeypatch.setattr(soundrestore.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(soundrestore.settings, "load_app", lambda: config)
    monkeypatch.setattr(soundrestore, "AgentLink", Link)
    broken = [True]

    def apply(link: Link) -> None:
        if broken[0]:
            raise RuntimeError("no sound hook")
    monkeypatch.setattr(soundrestore.silencer, "apply_saved", apply)
    told: list[int] = []
    restore = soundrestore.SoundRestore(told.append)
    for _ in range(soundrestore.TELL_AFTER - 1):
        restore.sync([4])
        now[0] += 6
    assert told == []                       # a game still starting fails the first tries
    for _ in range(4):
        restore.sync([4])
        now[0] += 6
    assert told == [4]                      # said once, not at every try
    broken[0] = False
    restore.sync([4])
    assert restore.failures == {}


def test_a_game_that_closed_before_it_took_the_list_is_forgotten(monkeypatch: Any) -> None:
    class Thread:
        def __init__(self, target: Any, **kwargs: Any): self.target = target
        def start(self) -> None: self.target()

    class Link:
        def __init__(self, pid: int, **kwargs: Any): pass
        def __enter__(self) -> "Link": return self
        def __exit__(self, *args: Any) -> None: pass

    def apply(link: Link) -> None:
        raise RuntimeError("no sound hook")
    monkeypatch.setattr(soundrestore.threading, "Thread", Thread)
    monkeypatch.setattr(soundrestore.settings, "load_app", lambda: {"sound_silencer": [{"id": 101, "name": "Step", "muted": True}]})
    monkeypatch.setattr(soundrestore, "AgentLink", Link)
    monkeypatch.setattr(soundrestore.silencer, "apply_saved", apply)
    restore = soundrestore.SoundRestore()
    restore.sync([4])
    assert restore.failures == {4: 1} and 4 in restore.retry
    restore.sync([])                        # the game closed; its number may go to another game
    assert restore.failures == {} and restore.retry == {}
