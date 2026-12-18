# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false, reportUnknownParameterType=false, reportMissingParameterType=false
"""Putting the agent's line into the game's options file: what is refused, what is recognised as the
same line, which games a reinstall concerns, and what the start says when the agent file is gone."""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from conftest import returning, stand_in
from unclefarmer import gameinstall, paths

wx = pytest.importorskip("wx")

from unclefarmer.gui import agentfix  # noqa: E402
from unclefarmer.gui.mainparts import editing  # noqa: E402


@pytest.fixture(autouse=True)
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    jar = tmp_path / "agent" / "unclefarmer-agent.jar"
    jar.parent.mkdir(parents=True)
    jar.write_bytes(b"PK")
    monkeypatch.setattr(paths, "AGENT_JAR", str(jar))
    monkeypatch.setattr(paths, "AGENT_RUN", str(tmp_path / "agent" / "run"))
    return tmp_path


def game(root: Path, options: bytes | None = None, name: str = "game") -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "mw.exe").write_bytes(b"MZ")
    if options is not None:
        (folder / gameinstall.VMOPTIONS).write_bytes(options)
    return folder


# ------------------------------------------------------------------ no line to a jar that isn't there
def test_install_refuses_when_the_agent_file_is_missing(sandbox: Path) -> None:
    folder = game(sandbox, b"-Xmx2g\r\n")
    os.unlink(paths.AGENT_JAR)
    with pytest.raises(gameinstall.AgentFileMissing):
        gameinstall.install(str(folder))
    assert (folder / gameinstall.VMOPTIONS).read_bytes() == b"-Xmx2g\r\n"        # nothing written
    assert not (folder / (gameinstall.VMOPTIONS + ".bak-unclefarmer")).exists()
    assert not os.path.exists(paths.AGENT_RUN)


def test_a_missing_agent_file_is_an_error_the_windows_catch(sandbox: Path) -> None:
    """The window's `except OSError` around install covers it."""
    os.unlink(paths.AGENT_JAR)
    with pytest.raises(OSError):
        gameinstall.install(str(game(sandbox)))


def test_removing_the_line_still_works_without_the_agent_file(sandbox: Path) -> None:
    folder = game(sandbox, ("-Xmx2g\r\n" + gameinstall.agent_line() + "\r\n").encode())
    os.unlink(paths.AGENT_JAR)
    gameinstall.uninstall(str(folder))
    assert (folder / gameinstall.VMOPTIONS).read_bytes() == b"-Xmx2g\r\n"


# ------------------------------------------------------------------ the player's other settings
def test_a_setting_in_the_windows_code_page_survives_install_and_remove(sandbox: Path) -> None:
    original = b"-Duser.name=Jos\xe9\r\n-Xmx2g\r\n"
    folder = game(sandbox, original)
    gameinstall.install(str(folder))
    assert (folder / gameinstall.VMOPTIONS).read_bytes() == original + (gameinstall.agent_line() + "\r\n").encode()
    gameinstall.uninstall(str(folder))
    assert (folder / gameinstall.VMOPTIONS).read_bytes() == original


def test_a_setting_with_a_character_that_splitlines_would_cut_stays_in_one_piece(sandbox: Path) -> None:
    original = b"-Dnote=a\x0bb\r\n-Dtitle=\xc2\x85z\r\n-Xmx2g\r\n"      # a vertical tab and U+0085 inside two options
    folder = game(sandbox, original)
    gameinstall.install(str(folder))
    assert (folder / gameinstall.VMOPTIONS).read_bytes() == original + (gameinstall.agent_line() + "\r\n").encode()
    gameinstall.uninstall(str(folder))
    assert (folder / gameinstall.VMOPTIONS).read_bytes() == original


# ------------------------------------------------------------------ the same line written another way
def written(line: str) -> bytes:
    return (line + "\r\n").encode()


@pytest.mark.parametrize("how", ["upper", "lower", "slash", "dots", "end slash"])
def test_the_same_agent_written_another_way_is_still_installed(sandbox: Path, how: str) -> None:
    jar, run = paths.AGENT_JAR, paths.AGENT_RUN
    name = os.path.basename(jar)        # the jar's own name is the marker and stays as it is
    if how == "upper":
        jar, run = os.path.dirname(jar).upper() + os.sep + name, run.upper()
    elif how == "lower":
        jar, run = os.path.dirname(jar).lower() + os.sep + name, run.lower()
    elif how == "slash":
        jar, run = jar.replace("\\", "/"), run.replace("\\", "/")
    elif how == "dots":
        jar = os.path.join(os.path.dirname(jar), "..", "agent", os.path.basename(jar))
    else:
        run += os.sep
    folder = game(sandbox, written("-Xmx2g") + written("-javaagent:%s=%s" % (jar, run)))
    assert gameinstall.status(str(folder)) == "installed"


def test_the_short_8_3_form_of_the_agent_folder_is_the_same_line(sandbox: Path) -> None:
    """The launcher passes Uncle Farmer's folder in its short form; a copy started another way writes the long one."""
    if sys.platform != "win32":
        pytest.skip("Windows short names")
    os.makedirs(paths.AGENT_RUN)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetShortPathNameW.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)

    def short(path: str) -> str:
        buf = ctypes.create_unicode_buffer(1024)
        return buf.value if kernel.GetShortPathNameW(path, buf, 1024) else path
    jar = os.path.join(short(os.path.dirname(paths.AGENT_JAR)), os.path.basename(paths.AGENT_JAR))
    run = short(paths.AGENT_RUN)
    if os.path.normcase(jar) == os.path.normcase(paths.AGENT_JAR):
        pytest.skip("this disk makes no short names")
    folder = game(sandbox, written("-javaagent:%s=%s" % (jar, run)))
    assert gameinstall.status(str(folder)) == "installed"


def test_another_copys_agent_stays_other(sandbox: Path) -> None:
    other = sandbox / "elsewhere" / "agent"
    folder = game(sandbox, written("-javaagent:%s=%s" % (other / "unclefarmer-agent.jar", other / "run")))
    assert gameinstall.status(str(folder)) == "other"
    mixed = game(sandbox, written("-javaagent:%s=%s" % (paths.AGENT_JAR, other / "run")), "mixed")
    assert gameinstall.status(str(mixed)) == "other"
    assert gameinstall.status(str(game(sandbox, written("-javaagent:unclefarmer-agent.jar"), "bare"))) == "other"


# ------------------------------------------------------------------ which games a reinstall concerns
def test_only_the_games_of_the_folder_are_stale(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import link
    mine, theirs = str(game(sandbox, name="a")), str(game(sandbox, name="b"))
    monkeypatch.setattr(gameinstall, "running_games", returning([(1, mine), (2, theirs), (3, mine.upper())]))
    monkeypatch.setattr(link, "agents", returning([(17311, 1, "s"), (17312, 2, "s"), (17313, 3, "s")]))
    versions = {1: gameinstall.AGENT_VERSION, 2: 0, 3: 3}
    monkeypatch.setattr(gameinstall, "_agent_version", stand_in(gameinstall._agent_version, versions.__getitem__))
    assert gameinstall.stale_games(mine) == [(3, 3)]            # game 2 is another copy, game 1 is up to date
    assert gameinstall.stale_games(theirs) == [(2, 0)]
    assert gameinstall.stale_games() == [(2, 0), (3, 3)]


def test_a_reinstall_closes_the_games_of_its_folder_and_the_unknown_agent_holders(sandbox: Path,
                                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    mine, theirs = str(game(sandbox, name="a")), str(game(sandbox, name="b"))
    monkeypatch.setattr(gameinstall, "running_games", returning([(1, mine), (2, theirs)]))
    monkeypatch.setattr(agentfix.updater, "agent_games", returning([2, 9]))     # 9: a renamed exe with our agent
    assert agentfix.running_pids(mine) == [1, 9]
    assert agentfix.running_pids(theirs) == [2, 9]
    assert agentfix.running_pids() == [1, 2, 9]                 # an update still closes everything


# ------------------------------------------------------------------ the start's check of the agent
class Said:
    def __init__(self) -> None:
        self.asked: list[str] = []
        self.errors: list[str] = []
        self.infos: list[str] = []
        self.answer = True
        self.removed: list[str] = []
        self.reinstalled: list[tuple[str, str]] = []
        self.spoken: list[str] = []


class Frame:
    runs: dict[int, Any] = {}
    destroyed = False

    check_agent = editing.EditingMixin.check_agent
    _agent_file_gone = getattr(editing.EditingMixin, "_agent_file_gone", None)
    _tell_agent_file_gone = editing.EditingMixin._tell_agent_file_gone
    reinstall_agent = editing.EditingMixin.reinstall_agent
    _install_agent = editing.EditingMixin._install_agent

    def __init__(self, said: Said) -> None:
        self.said = said
        self.s: dict[str, Any] = {}
        self.going = False

    def bots_going(self) -> bool:
        return self.going

    def say(self, text: str) -> None:
        self.said.spoken.append(text)


@pytest.fixture
def said(monkeypatch: pytest.MonkeyPatch) -> Said:
    s = Said()
    monkeypatch.setattr(editing, "ask", lambda _w, text, *a, **k: s.asked.append(text) or s.answer)
    monkeypatch.setattr(editing, "ask_ok", lambda _w, text, *a, **k: s.asked.append(text) or s.answer)
    monkeypatch.setattr(editing, "error", lambda _w, text, *a, **k: s.errors.append(text))
    monkeypatch.setattr(editing, "info", lambda _w, text, *a, **k: s.infos.append(text))
    monkeypatch.setattr(gameinstall, "uninstall", lambda folder: s.removed.append(folder))
    return s


def test_the_start_offers_to_take_out_a_line_that_points_at_a_missing_agent(sandbox: Path, said: Said,
                                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    folder = game(sandbox, written(gameinstall.agent_line()))
    os.unlink(paths.AGENT_JAR)
    frame = Frame(said)
    frame.reinstall_agent = lambda *a: said.reinstalled.append(a)           # type: ignore[method-assign]
    frame.check_agent(str(folder))
    assert len(said.asked) == 1 and paths.AGENT_JAR in said.asked[0]
    assert said.removed == [str(folder)] and said.reinstalled == [] and len(said.infos) == 1
    said.answer, said.removed[:] = False, []
    frame.check_agent(str(folder))
    assert said.removed == []                                               # the player said no


@pytest.mark.parametrize("line", ["-Xmx2g", "-javaagent:C:\\Old\\unclefarmer-agent.jar=C:\\Old\\run"])
def test_the_start_does_not_ask_for_a_reinstall_that_could_only_fail_but_tells_the_player(
        sandbox: Path, said: Said, line: str) -> None:
    """No line yet, or another copy's line that the game still loads fine: nothing to ask, nothing to
    remove; but the player is told, once, that the agent file is gone and what to do."""
    folder = game(sandbox, written(line))
    os.unlink(paths.AGENT_JAR)
    frame = Frame(said)
    frame.reinstall_agent = lambda *a: said.reinstalled.append(a)           # type: ignore[method-assign]
    frame.check_agent(str(folder))
    assert said.asked == [] and said.removed == [] and said.reinstalled == []
    assert len(said.errors) == 1 and said.spoken == []
    assert "The agent file is missing from Uncle Farmer's agent folder." in said.errors[0]
    assert "download Uncle Farmer again" in said.errors[0]


@pytest.mark.parametrize("why", ["a bot is going", "a schedule is on", "a disabled schedule only"])
def test_the_missing_agent_file_is_said_without_a_box_when_nobody_may_be_there_to_close_it(
        sandbox: Path, said: Said, why: str) -> None:
    from types import SimpleNamespace
    folder = game(sandbox, written("-Xmx2g"))
    os.unlink(paths.AGENT_JAR)
    frame = Frame(said)
    if why == "a bot is going":
        frame.going = True
    else:
        frame.scheduler = SimpleNamespace(items=[{"enabled": why == "a schedule is on"}])     # type: ignore[attr-defined]
    frame.check_agent(str(folder))
    if why == "a disabled schedule only":
        assert len(said.errors) == 1 and said.spoken == []
    else:
        assert said.errors == [] and len(said.spoken) == 1 and "agent file is missing" in said.spoken[0]


def test_nothing_is_said_at_the_start_while_the_agent_file_is_there(sandbox: Path, said: Said) -> None:
    folder = game(sandbox, written("-Xmx2g"))
    frame = Frame(said)
    frame.reinstall_agent = lambda *a: said.reinstalled.append(a)           # type: ignore[method-assign]
    frame.check_agent(str(folder))
    assert said.errors == [] and said.spoken == [] and len(said.reinstalled) == 1


def test_the_start_looks_only_at_the_games_of_the_game_folder(sandbox: Path, said: Said,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    folder = game(sandbox, written(gameinstall.agent_line()))
    seen: list[Any] = []
    monkeypatch.setattr(gameinstall, "stale_games", lambda f=None: seen.append(f) or [])
    frame = Frame(said)
    frame.reinstall_agent = lambda *a: said.reinstalled.append(a)           # type: ignore[method-assign]
    frame.check_agent(str(folder))
    assert seen == [str(folder)] and said.reinstalled == []


def test_the_reinstall_asks_about_the_games_of_the_folder_and_says_what_ending_means(sandbox: Path, said: Said,
                                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []
    monkeypatch.setattr(agentfix, "running_pids", lambda f=None: seen.append(f) or [5, 6])
    closed: list[list[int]] = []
    monkeypatch.setattr(agentfix, "close_then", lambda pids, then, **k: closed.append(pids))
    frame = Frame(said)
    frame.reinstall_agent("C:/Games/MW", "x")
    assert seen == ["C:/Games/MW"] and closed == [[5, 6]]
    assert "ended at once" in said.asked[0] and "(2 open)" in said.asked[0]


def test_a_failed_install_after_closing_says_the_agent_file_is_missing(sandbox: Path, said: Said) -> None:
    folder = game(sandbox)
    os.unlink(paths.AGENT_JAR)
    Frame(said)._install_agent(str(folder), [])
    assert len(said.errors) == 1 and "agent file is missing" in said.errors[0] and not said.infos
