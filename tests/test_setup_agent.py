# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""Settings, Install and Remove of the agent: Remove is always allowed and says it is done; Install writes the
line during a bot too, and only refuses to close the games while a bot runs (the player closes them)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from conftest import as_kind, stand_in  # noqa: E402
from unclefarmer import gameinstall  # noqa: E402
from unclefarmer.gui import setup  # noqa: E402
from unclefarmer.gui.mainparts import editing  # noqa: E402


@pytest.fixture(scope="module")
def top() -> Iterator[Any]:
    app = wx.App.Get() or wx.App(False)
    try:
        win = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield win
    win.Destroy()
    del app


class Calls:
    def __init__(self) -> None:
        self.installed: list[str] = []
        self.removed: list[str] = []
        self.errors: list[str] = []
        self.infos: list[str] = []


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Calls:
    c = Calls()
    monkeypatch.setattr(gameinstall, "install", stand_in(gameinstall.install, lambda folder: c.installed.append(folder)))
    monkeypatch.setattr(gameinstall, "uninstall", stand_in(gameinstall.uninstall, lambda folder: c.removed.append(folder)))
    monkeypatch.setattr(setup, "error", stand_in(setup.error, lambda parent, message, title=None: c.errors.append(message)))
    monkeypatch.setattr(setup, "info", stand_in(setup.info, lambda parent, message, title=None: c.infos.append(message)))
    monkeypatch.setattr(setup, "ask", stand_in(setup.ask, lambda *a, **k: True))
    monkeypatch.setattr(setup.agentfix, "running_pids", stand_in(setup.agentfix.running_pids, lambda folder=None: []))
    return c


def settings_window(top: Any, **fields: Any) -> Any:
    """The frame's own open_setup, with Install or Remove pressed inside the window and Cancel after it."""
    members = {"open_setup": editing.EditingMixin.open_setup, "bots_going": getattr(editing.EditingMixin, "bots_going", None)}
    frame = type("Frame", (wx.Frame,), {k: v for k, v in members.items() if v is not None})(None)
    frame.s = {"game_folder": "C:/Games/Mist World"}      # (not empty: the window would look for a running game)
    frame.runs = {}
    for k, v in fields.items():
        setattr(frame, k, v)
    return frame


def press(monkeypatch: pytest.MonkeyPatch, button: str) -> None:
    def show(self: setup.SetupDialog) -> int:
        self.folder.ChangeValue("C:/Games/Mist World")
        getattr(self, button)(as_kind(wx.CommandEvent, None))
        return wx.ID_CANCEL
    monkeypatch.setattr(setup.SetupDialog, "ShowModal", show)


BUSY = [{"runs": {7: object()}}, {"chain_state": object()}, {"transfer_job": object()},
        {"carry_queue": [("Hero", {}, ("plan", "Mermaid"), 0.0)]}, {"carry_closing": {"Hero"}}]


@pytest.mark.parametrize("busy", BUSY, ids=["a run", "a chain", "a transfer", "a queued run", "a closing run"])
def test_remove_is_always_allowed_during_a_bot(top: Any, calls: Calls, monkeypatch: pytest.MonkeyPatch,
                                               busy: dict[str, Any]) -> None:
    frame = settings_window(top, **busy)
    try:
        press(monkeypatch, "on_remove")
        frame.open_setup()
        assert calls.removed == ["C:/Games/Mist World"] and calls.errors == []
    finally:
        frame.Destroy()


@pytest.mark.parametrize("busy", BUSY, ids=["a run", "a chain", "a transfer", "a queued run", "a closing run"])
def test_install_during_a_bot_writes_the_line_but_closes_no_game(top: Any, calls: Calls,
                                                                 monkeypatch: pytest.MonkeyPatch,
                                                                 busy: dict[str, Any]) -> None:
    monkeypatch.setattr(setup.agentfix, "running_pids", lambda folder=None: [3])
    monkeypatch.setattr(setup, "ask_ok", lambda *a, **k: pytest.fail("a game was offered to be closed under a bot"))
    frame = settings_window(top, **busy)
    try:
        press(monkeypatch, "on_install")
        frame.open_setup()
        assert calls.installed == ["C:/Games/Mist World"] and calls.errors == []
        assert len(calls.infos) == 1 and "no game is closed" in calls.infos[0]
    finally:
        frame.Destroy()


def test_install_and_remove_work_when_nothing_runs(top: Any, calls: Calls, monkeypatch: pytest.MonkeyPatch) -> None:
    frame = settings_window(top)
    try:
        press(monkeypatch, "on_install")
        frame.open_setup()
        assert calls.installed == ["C:/Games/Mist World"] and calls.errors == []
        press(monkeypatch, "on_remove")
        frame.open_setup()
        assert calls.removed == ["C:/Games/Mist World"] and calls.errors == []
        assert any("Cancel doesn't bring it back" in line for line in calls.infos)
    finally:
        frame.Destroy()


def test_a_run_that_starts_while_the_window_is_open_is_seen(top: Any, calls: Calls,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """Whether a bot runs is asked when Install would close the games, not when the window opened."""
    monkeypatch.setattr(setup.agentfix, "running_pids", lambda folder=None: [3])
    monkeypatch.setattr(setup, "ask_ok", lambda *a, **k: pytest.fail("a game was offered to be closed under a bot"))
    frame = settings_window(top)
    try:
        def show(self: setup.SetupDialog) -> int:
            frame.runs[7] = object()                    # a bot starts (a schedule, a chain) while Settings is open
            self.on_install(as_kind(wx.CommandEvent, None))
            return wx.ID_CANCEL
        monkeypatch.setattr(setup.SetupDialog, "ShowModal", show)
        frame.open_setup()
        assert calls.installed == ["C:/Games/Mist World"] and calls.errors == []
        assert len(calls.infos) == 1 and "no game is closed" in calls.infos[0]
    finally:
        frame.Destroy()


def test_install_is_off_while_the_agent_file_is_missing(top: Any, calls: Calls, tmp_path: Path,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    game = tmp_path / "game"
    game.mkdir()
    (game / "mw.exe").write_bytes(b"MZ")
    jar = tmp_path / "agent.jar"
    monkeypatch.setattr(setup.paths, "AGENT_JAR", str(jar))
    frame = settings_window(top)
    seen: list[bool] = []

    def show(self: setup.SetupDialog) -> int:
        self.folder.ChangeValue(str(game))
        self.refresh()
        seen.append(self.install_btn.IsEnabled())
        jar.write_bytes(b"PK")
        self.refresh()
        seen.append(self.install_btn.IsEnabled())
        return wx.ID_CANCEL
    try:
        monkeypatch.setattr(setup.SetupDialog, "ShowModal", show)
        frame.open_setup()
        assert seen == [False, True]
    finally:
        frame.Destroy()


def test_install_says_the_agent_file_is_missing_and_closes_nothing(top: Any, calls: Calls,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(folder: str) -> None:
        raise gameinstall.AgentFileMissing("the agent file is missing")
    monkeypatch.setattr(gameinstall, "install", stand_in(gameinstall.install, refuse))
    closed: list[Any] = []
    monkeypatch.setattr(setup.agentfix, "close_then", lambda *a, **k: closed.append(a))
    frame = settings_window(top)
    try:
        press(monkeypatch, "on_install")
        frame.open_setup()
        assert len(calls.errors) == 1 and "agent file is missing from Uncle Farmer's agent folder" in calls.errors[0]
        assert closed == []
    finally:
        frame.Destroy()


def test_install_closes_only_the_games_of_the_folder_it_wrote_in(top: Any, calls: Calls,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[Any] = []
    monkeypatch.setattr(setup.agentfix, "running_pids", lambda folder=None: asked.append(folder) or [3])
    texts: list[str] = []
    monkeypatch.setattr(setup, "ask_ok", lambda _w, text, *a, **k: texts.append(text) or False)
    frame = settings_window(top)
    try:
        press(monkeypatch, "on_install")
        frame.open_setup()
        assert asked == ["C:/Games/Mist World"]
        assert "ended at once" in texts[0] and "(1 open)" in texts[0]
    finally:
        frame.Destroy()


def test_install_then_cancel_keeps_the_game_folder_it_was_installed_in(top: Any, calls: Calls,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    saved: list[str] = []
    monkeypatch.setattr(editing, "save_file", stand_in(editing.save_file, lambda parent, writer, s, **k: saved.append(s["game_folder"]) or True))
    monkeypatch.setattr(gameinstall, "running_game_folder", stand_in(gameinstall.running_game_folder, lambda: ""))
    frame = settings_window(top)
    frame.s["game_folder"] = ""
    try:
        press(monkeypatch, "on_install")
        frame.open_setup()
        assert calls.installed == ["C:/Games/Mist World"]
        assert frame.s["game_folder"] == "C:/Games/Mist World" and saved == ["C:/Games/Mist World"]
    finally:
        frame.Destroy()


def test_install_then_remove_then_cancel_keeps_nothing(top: Any, calls: Calls, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(editing, "save_file", stand_in(editing.save_file, lambda *a, **k: pytest.fail("nothing to save")))
    frame = settings_window(top)
    frame.s["game_folder"] = ""
    monkeypatch.setattr(gameinstall, "running_game_folder", stand_in(gameinstall.running_game_folder, lambda: ""))

    def show(self: setup.SetupDialog) -> int:
        self.folder.ChangeValue("C:/Games/Mist World")
        self.on_install(as_kind(wx.CommandEvent, None))
        self.on_remove(as_kind(wx.CommandEvent, None))
        return wx.ID_CANCEL
    monkeypatch.setattr(setup.SetupDialog, "ShowModal", show)
    try:
        frame.open_setup()
        assert calls.installed == ["C:/Games/Mist World"] and calls.removed == ["C:/Games/Mist World"]
        assert frame.s["game_folder"] == ""
    finally:
        frame.Destroy()


def test_cancel_without_installing_changes_nothing(top: Any, calls: Calls, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(editing, "save_file", stand_in(editing.save_file, lambda *a, **k: pytest.fail("nothing to save")))
    frame = settings_window(top)
    frame.s["game_folder"] = "C:/Other"
    try:
        monkeypatch.setattr(setup.SetupDialog, "ShowModal", lambda self: wx.ID_CANCEL)
        frame.open_setup()
        assert frame.s["game_folder"] == "C:/Other"
    finally:
        frame.Destroy()


def test_a_refused_install_names_the_file_and_the_state_is_shown_again(top: Any, calls: Calls,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(folder: str) -> None:
        raise PermissionError(13, "the file is read-only", folder)
    monkeypatch.setattr(gameinstall, "install", stand_in(gameinstall.install, refuse))
    shown: list[str] = []
    real = setup.SetupDialog.refresh
    monkeypatch.setattr(setup.SetupDialog, "refresh", lambda self: (shown.append("refresh"), real(self))[1])
    frame = settings_window(top)
    try:
        press(monkeypatch, "on_install")
        frame.open_setup()
        assert len(calls.errors) == 1 and "mw.exe.vmoptions" in calls.errors[0]
        assert shown[-1] == "refresh" and len(shown) >= 2          # at the window's making, and after the refusal
    finally:
        frame.Destroy()
