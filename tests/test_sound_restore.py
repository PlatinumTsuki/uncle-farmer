"""Saved rules are restored once per game, without overwriting later script choices."""
from typing import Any

from unclefarmer import soundrestore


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


def test_corrupt_and_absent_configuration_does_not_unmute(monkeypatch: Any) -> None:
    class Thread:
        def __init__(self, target: Any, **kwargs: Any): self.target = target
        def start(self) -> None: self.target()
    monkeypatch.setattr(soundrestore.threading, "Thread", Thread)
    def forbidden(*args: Any, **kwargs: Any) -> None: raise AssertionError("must not touch audio")
    monkeypatch.setattr(soundrestore, "AgentLink", forbidden)
    restore = soundrestore.SoundRestore()
    for config in ({}, {"sound_silencer": "bad"}, {"sound_silencer": [{"id": -1}]}):
        monkeypatch.setattr(soundrestore.settings, "load_app", lambda: config)
        restore.sync([1])
        assert not restore.lock.locked()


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
