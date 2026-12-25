"""Named sound choices survive restarts and failed agent requests."""

import gzip
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import jsonio, settings, silencer
from unclefarmer.link import AgentError


class Link:
    def __init__(self, error: Exception | None = None, hooked: bool = True):
        self.commands: list[str] = []
        self.error = error
        self.hooked = hooked

    def json(self, line: str) -> Any:
        self.commands.append(line)
        if self.error:
            raise self.error
        return dict(hooked=self.hooked, reason="test", watch="off", mute=line.split(" ", 1)[-1],
                    observed=0, dropped=0, live_muted=0, unsupported=0)


@pytest.fixture
def app_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings.paths, "SETTINGS", str(path))
    return path


def row(sound_id: int = 7, name: str = "Fireball", muted: bool = True) -> dict[str, Any]:
    return dict(id=sound_id, name=name, muted=muted)


def test_save_and_reload_preserves_names_flags_and_other_settings(app_file: Path):
    settings.save_app(dict(language="ur", speak=False, unrelated={"keep": 1}))
    link = Link()
    silencer.save([row(name="  Fireball  "), row(8, "Bird", False)], link)
    assert silencer.load() == [row(), row(8, "Bird", False)]
    assert link.commands == ["soundmute 7"]
    app = settings.load_app()
    assert app["language"] == "ur" and app["speak"] is False and app["unrelated"] == {"keep": 1}
    assert app_file.exists()


@pytest.mark.parametrize("rows", [None, {}, [row(True)], [row(0)], [row(100000)], [row(), row()],
                                  [row(name="a\nb")], [row(name="x" * 101)], [row() | {"muted": 1}],
                                  [{"id": 7, "muted": True}], [row(name="a\x00b")]])
def test_invalid_rows_rejected_before_save(app_file: Path, rows: object):
    link = Link()
    with pytest.raises(ValueError):
        silencer.save(rows, link)
    assert not app_file.exists() and not link.commands


def test_renaming_reordering_and_removing_preserve_matching_id_data(app_file: Path):
    silencer.save([row(1, "First"), row(2, "Second", False)], Link())
    rows = silencer.load()
    rows[1]["name"] = "Renamed second"
    silencer.save(list(reversed(rows)), Link())
    assert silencer.load() == [row(2, "Renamed second", False), row(1, "First")]
    link = Link()
    silencer.save(silencer.load()[:1], link)
    assert link.commands == ["soundmute off"]


def test_cancelled_local_edits_do_not_persist(app_file: Path):
    silencer.save([row()], Link())
    before = app_file.read_bytes()
    pending = silencer.load()
    pending[0]["muted"] = False
    pending[0]["name"] = "Pending"
    assert app_file.read_bytes() == before
    assert silencer.load() == [row()]


@pytest.mark.parametrize("link", [Link(AgentError("closed")), Link(hooked=False)])
def test_agent_failure_keeps_saved_choices_and_reports_unconfirmed(app_file: Path, link: Link):
    with pytest.raises(AgentError, match="saved.*could not be confirmed"):
        silencer.save([row()], link)
    assert silencer.load() == [row()]


def test_a_list_with_nothing_muted_needs_no_hook(app_file: Path):
    # agent 68 hooks the game's sounds only once something is muted or watched
    link = Link(hooked=False)
    silencer.save([row(muted=False)], link)
    silencer.apply_saved(link)
    assert silencer.load() == [row(muted=False)]


def test_disk_failure_does_not_apply_mute(app_file: Path, monkeypatch: pytest.MonkeyPatch):
    def fail(_path: str, _obj: object, **_kw: object) -> None:
        raise OSError("disk full")
    monkeypatch.setattr(settings.json, "save", fail)
    link = Link()
    with pytest.raises(OSError, match="disk full"):
        silencer.save([row()], link)
    assert not link.commands and not app_file.exists()


def test_corrupt_sound_list_loads_empty_without_rewriting(app_file: Path, monkeypatch: pytest.MonkeyPatch):
    messages: list[str] = []
    def log(line: str, level: str = "INFO") -> None:
        messages.append(line)
    monkeypatch.setattr(silencer.applog, "write", log)
    jsonio.save(str(app_file), {"sound_silencer": [row(), row()]})
    before = app_file.read_bytes()
    assert silencer.load() == []
    assert app_file.read_bytes() == before
    assert messages and "sound list" in messages[0]


def test_apply_saved_replays_only_muted_ids(app_file: Path):
    silencer.save([row(7), row(8), row(10, muted=False)], Link())
    link = Link()
    silencer.apply_saved(link)
    assert link.commands == ["soundmute 7-8"]


def test_known_ids_assets_and_index_precedence(tmp_path: Path, app_file: Path, monkeypatch: pytest.MonkeyPatch):
    game = tmp_path / "game"
    assets = game / "sound"
    assets.mkdir(parents=True)
    for name in ("7.wav", "8.ogg", "0.wav", "100000.wav", "wrong.wav", "42"):
        (assets / name).write_bytes(b"sound")
    (assets / "9.wav").mkdir()
    def folder(pid: int | None, fallback: str = "") -> str:
        return str(game)
    monkeypatch.setattr(silencer.gameinstall, "folder_of", folder)
    assert silencer.known_ids(123) == {7, 8}
    with gzip.open(game / "sound-index.csv.gz", "wt", encoding="utf-8") as stream:
        stream.write("id,name\n11,Bell\n12,Clang\n-1,Invalid\n100000,Invalid\n")
    assert silencer.known_ids(123) == {11, 12}


def test_bad_index_is_not_silently_replaced_with_assets(tmp_path: Path, app_file: Path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / "sound-index.csv.gz").write_bytes(b"broken")
    def folder(pid: int | None, fallback: str = "") -> str:
        return str(tmp_path)
    def log(line: str, level: str = "INFO") -> None:
        pass
    monkeypatch.setattr(silencer.gameinstall, "folder_of", folder)
    monkeypatch.setattr(silencer.applog, "write", log)
    assert silencer.known_ids(123) == set()


def test_cleared_names_survive_reopening_with_original_ids_and_mute_flags(app_file: Path):
    silencer.save([row(7, "First", True), row(8, "Second", False)], Link())
    draft = silencer.load()
    for entry in draft:
        entry["name"] = ""
    assert silencer.load()[0]["name"] == "First"
    link = Link()
    silencer.save(draft, link)
    assert silencer.load() == [row(7, "", True), row(8, "", False)]
    assert link.commands == ["soundmute 7"]


def test_a_damaged_index_gives_no_known_sounds_instead_of_a_crash(tmp_path: Path, app_file: Path, monkeypatch: pytest.MonkeyPatch):
    """The sounds are read on a worker: a damaged (not merely truncated) index must not kill it silently."""
    lines = "".join("%d,Sound\n" % n for n in range(1, 4000))
    packed = bytearray(gzip.compress(lines.encode("utf-8")))
    for at in range(30, 60):
        packed[at] ^= 0xFF
    (tmp_path / "sound-index.csv.gz").write_bytes(bytes(packed))
    def folder(pid: int | None, fallback: str = "") -> str:
        return str(tmp_path)
    def log(line: str, level: str = "INFO") -> None:
        pass
    monkeypatch.setattr(silencer.gameinstall, "folder_of", folder)
    monkeypatch.setattr(silencer.applog, "write", log)
    assert silencer.known_ids(123) == set()


def test_strict_load_raises_for_an_invalid_list_that_the_plain_load_empties(app_file: Path):
    jsonio.save(str(app_file), {"sound_silencer": [row(), row()]})
    assert silencer.load() == []
    with pytest.raises(ValueError, match="already in the list"):
        silencer.load(strict=True)


def unreadable(monkeypatch: pytest.MonkeyPatch, app_file: Path) -> None:
    """settings.json is there, but something else holds it just now."""
    real = settings.json.read

    def read(path: str) -> Any:
        if path == str(app_file):
            raise PermissionError("in use")
        return real(path)
    monkeypatch.setattr(settings.json, "read", read)


def test_an_unreadable_settings_file_is_not_an_empty_list(app_file: Path, monkeypatch: pytest.MonkeyPatch):
    silencer.save([row(7)], Link())
    unreadable(monkeypatch, app_file)
    assert silencer.load() == []
    with pytest.raises(OSError, match="can't read"):
        silencer.load(strict=True)


def test_applying_the_saved_list_never_unmutes_on_a_failed_read(app_file: Path, monkeypatch: pytest.MonkeyPatch):
    silencer.save([row(7)], Link())
    unreadable(monkeypatch, app_file)
    link = Link()
    with pytest.raises(OSError):
        silencer.apply_saved(link)
    assert link.commands == []


# ---------------------------------------------------------------- a script holds the game's one mute list
GAME = 7


class Game(Link):
    """A link to a game with a process number, which says why it broke as a real one does."""
    pid: int | None = GAME

    def __init__(self, error: Exception | None = None, hooked: bool = True):
        super().__init__(error, hooked)
        self.broken: str | None = None

    def json(self, line: str) -> Any:
        if self.broken:
            raise AgentError(self.broken)
        return super().json(line)

    def __enter__(self) -> "Game":
        return self

    def __exit__(self, *exc: object) -> None:
        pass


class Opener:
    """What AgentLink makes in silencer.py: a new connection, or the error it fails with."""

    def __init__(self, link: Game | None = None, error: str = "no_game") -> None:
        self.link, self.error, self.made = link, error, 0

    def __call__(self, pid: int | None = None, **kwargs: Any) -> Game:
        self.made += 1
        if self.link is None:
            raise AgentError(self.error)
        return self.link


def held(pid: int | None = GAME) -> None:
    silencer.script_takes(pid)


def test_a_save_while_a_script_holds_the_game_keeps_the_list_and_sends_nothing(app_file: Path):
    held()
    link = Game()
    assert silencer.save([row(8)], link, pid=GAME) is False
    assert silencer.load() == [row(8)] and link.commands == []         # saved, not applied
    assert silencer.script_holds(GAME)


def go_stale() -> None:
    """A script held the game and its put back failed (the game answered, with an error)."""
    held()
    with pytest.raises(AgentError):
        silencer.put_back(Game(AgentError("no sound")))
    assert silencer.needs_putting_back(GAME)


def test_a_save_is_applied_and_settles_a_game_that_waited_for_the_list(app_file: Path):
    go_stale()
    link = Game()
    assert silencer.save([row(8)], link, pid=GAME) is True
    assert link.commands == ["soundmute 8"] and not silencer.needs_putting_back(GAME)


def test_a_save_without_a_pid_is_applied_as_before(app_file: Path):
    link = Link()
    assert silencer.save([row()], link) is True and link.commands == ["soundmute 7"]


def test_a_save_that_cannot_be_applied_is_still_reported_and_keeps_the_game_stale(app_file: Path):
    go_stale()
    with pytest.raises(AgentError, match="could not be confirmed"):
        silencer.save([row()], Game(AgentError("timed out")), pid=GAME)
    assert silencer.needs_putting_back(GAME) and silencer.load() == [row()]


def test_put_back_sends_the_saved_list_and_lets_the_game_go(app_file: Path):
    silencer.save([row(7), row(9, muted=False)], Game())
    held()
    link = Game()
    assert silencer.put_back(link) is True
    assert link.commands == ["soundmute 7"] and not silencer.script_holds(GAME) and not silencer.needs_putting_back(GAME)


@pytest.mark.parametrize("saved", [None, [], [row(muted=False)]], ids=["none saved", "empty", "nothing muted"])
def test_put_back_with_nothing_to_restore_unmutes_the_game(app_file: Path, saved: list[dict[str, Any]] | None):
    if saved is not None:
        settings.update_app({silencer.KEY: saved})
    held()
    link = Game()
    assert silencer.put_back(link) is True and link.commands == ["soundmute off"]


def test_put_back_never_takes_an_unreadable_list_for_empty(app_file: Path, monkeypatch: pytest.MonkeyPatch):
    silencer.save([row(7)], Game())
    unreadable(monkeypatch, app_file)
    held()
    link = Game()
    with pytest.raises(OSError):
        silencer.put_back(link)
    assert link.commands == [] and silencer.needs_putting_back(GAME) and not silencer.script_holds(GAME)


def test_put_back_does_not_apply_an_invalid_list_either(app_file: Path):
    jsonio.save(str(app_file), {"sound_silencer": [row(), row()]})
    held()
    link = Game()
    with pytest.raises(ValueError, match="already in the list"):
        silencer.put_back(link)
    assert link.commands == [] and silencer.needs_putting_back(GAME)


def test_put_back_uses_a_new_connection_when_the_runs_link_broke(app_file: Path, monkeypatch: pytest.MonkeyPatch):
    silencer.save([row(7)], Game())
    fresh = Game()
    opener = Opener(fresh)
    monkeypatch.setattr(silencer, "AgentLink", opener)
    link = Game()
    link.broken = "timed out"
    held()
    assert silencer.put_back(link) is True
    assert fresh.commands == ["soundmute 7"] and opener.made == 1 and not silencer.needs_putting_back(GAME)


def test_a_quick_put_back_asks_over_a_new_connection_first(app_file: Path, monkeypatch: pytest.MonkeyPatch):
    silencer.save([row(7)], Game())
    fresh = Game()
    monkeypatch.setattr(silencer, "AgentLink", Opener(fresh))
    link = Game()
    held()
    assert silencer.put_back(link, quick=True) is True
    assert fresh.commands == ["soundmute 7"] and link.commands == []


def test_a_quick_put_back_that_finds_no_game_does_not_wait_on_the_runs_link(app_file: Path, monkeypatch: pytest.MonkeyPatch):
    silencer.save([row(7)], Game())
    monkeypatch.setattr(silencer, "AgentLink", Opener())
    link = Game()
    held()
    assert silencer.put_back(link, quick=True) is False
    assert link.commands == [] and silencer.stale_games() == [] and not silencer.script_holds(GAME)


def test_a_game_that_is_gone_leaves_no_trace(app_file: Path, monkeypatch: pytest.MonkeyPatch):
    silencer.save([row(7)], Game())
    monkeypatch.setattr(silencer, "AgentLink", Opener())
    link = Game()
    link.broken = "closed"
    held()
    assert silencer.put_back(link) is False
    assert not silencer.script_holds(GAME) and not silencer.needs_putting_back(GAME)


def test_both_connections_failing_leaves_the_game_stale(app_file: Path, monkeypatch: pytest.MonkeyPatch):
    silencer.save([row(7)], Game())
    monkeypatch.setattr(silencer, "AgentLink", Opener(error="refused"))
    link = Game()
    link.broken = "closed"
    held()
    with pytest.raises(AgentError, match="refused"):
        silencer.put_back(link)
    assert silencer.needs_putting_back(GAME) and silencer.stale_games() == [GAME]


def test_an_answer_from_the_game_is_not_asked_again_over_a_new_connection(app_file: Path, monkeypatch: pytest.MonkeyPatch):
    silencer.save([row(7)], Game())
    opener = Opener(Game())
    monkeypatch.setattr(silencer, "AgentLink", opener)
    link = Game(hooked=False)
    held()
    with pytest.raises(AgentError, match="observer is unavailable"):
        silencer.put_back(link)
    assert opener.made == 0 and silencer.needs_putting_back(GAME)


def test_whatever_goes_wrong_the_script_no_longer_holds_the_game(app_file: Path):
    silencer.save([row(7)], Game())
    held()
    link = Game(RuntimeError("a bug"))                 # not an AgentError: nothing here expects it
    with pytest.raises(RuntimeError, match="a bug"):
        silencer.put_back(link)
    assert not silencer.script_holds(GAME) and silencer.needs_putting_back(GAME)


def test_give_back_says_what_happened_and_never_raises_what_it_expects(app_file: Path):
    said: list[str] = []
    silencer.give_back(Game(), said.append)                     # no script held the game: nothing, not a word
    assert said == []
    silencer.save([row(7)], Game())
    held()
    silencer.give_back(Game(), said.append)
    assert said == ["the Sound Silencer's list is back in the game"]
    held()
    silencer.give_back(Game(AgentError("no sound")), said.append)
    assert said[-1] == "the Sound Silencer's list wasn't put back: no sound" and silencer.needs_putting_back(GAME)


def test_give_back_lets_a_bug_reach_carry_on_but_still_releases_the_game(app_file: Path):
    silencer.save([row(7)], Game())
    held()
    said: list[str] = []
    with pytest.raises(RuntimeError, match="a bug"):             # (the tests make a carried-on failure fatal)
        silencer.give_back(Game(RuntimeError("a bug")), said.append)
    assert said == ["the Sound Silencer's list wasn't put back: a bug"]
    assert not silencer.script_holds(GAME) and silencer.needs_putting_back(GAME)


def test_two_games_are_independent(app_file: Path):
    other = GAME + 1
    held()
    second = Game()
    second.pid = other
    assert silencer.save([row(5)], second, pid=other) is True and second.commands == ["soundmute 5"]
    assert silencer.script_holds(GAME) and not silencer.script_holds(other)


def test_game_turn_is_one_at_a_time_per_game():
    import threading
    inside = threading.Event()
    release = threading.Event()
    order: list[str] = []

    def first() -> None:
        with silencer.game_turn(GAME):
            order.append("first in")
            inside.set()
            release.wait(5)
            order.append("first out")

    def second() -> None:
        with silencer.game_turn(GAME):
            order.append("second")
    one = threading.Thread(target=first)
    one.start()
    assert inside.wait(5)
    two = threading.Thread(target=second)
    two.start()
    with silencer.game_turn(GAME + 1) as free:          # another game has its own turn
        assert free is True
    with silencer.game_turn(GAME, wait=False) as taken:          # one that won't wait is told so
        assert taken is False
    two.join(0.2)
    assert order == ["first in"]                          # the second waits its turn
    release.set()
    one.join(5)
    two.join(5)
    assert order == ["first in", "first out", "second"]


def test_a_game_without_a_known_number_still_has_a_turn_and_a_state():
    with silencer.game_turn(None) as taken:
        assert taken is True
        silencer.script_takes(None)
    assert silencer.script_holds(None) and silencer.stale_games() == []
    silencer.settled(None)
    assert not silencer.script_holds(None)


def test_an_old_saved_list_loads_and_saves_unchanged(app_file: Path):
    """The file's format is the one the Silencer always had: a list of {id, name, muted}."""
    old = [dict(id=7, name="Fireball", muted=True), dict(id=8, name="", muted=False)]
    settings.save_app(dict(language="ur", sound_silencer=old, unrelated={"keep": 1}))
    assert silencer.load(strict=True) == old
    link = Game()
    silencer.save(silencer.load(), link, pid=GAME)
    assert silencer.load() == old and link.commands == ["soundmute 7"]
    app = settings.load_app()
    assert app["language"] == "ur" and app["unrelated"] == {"keep": 1}
    held()
    silencer.put_back(link)
    assert silencer.load() == old and settings.load_app()["language"] == "ur"
