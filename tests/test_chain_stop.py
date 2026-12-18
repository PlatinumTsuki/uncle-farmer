# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false, reportUnusedImport=false
"""The character chain on the main window: the log-out between two characters ends when the chain is
stopped (as the transfer's does), and the chain going between two runs counts as a bot going."""

from __future__ import annotations

import threading
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from test_chain_window import A, B, Frame, going, later  # noqa: E402, F401
from unclefarmer import settings  # noqa: E402
from unclefarmer.engine import bot as bot_module, chain, logout  # noqa: E402
from unclefarmer.gui.mainparts import chain as part, editing, updates  # noqa: E402


class SeenBot:
    """A stand-in bot that keeps the stop event it was given."""
    made: list[SeenBot] = []

    def __init__(self, link: Any, profile: Any, log: Any, stop_event: threading.Event, clock: Any = None) -> None:
        self.stop_event = stop_event
        self.profile_key = ""
        SeenBot.made.append(self)


class Link:
    def __init__(self, pid: int, timeout: float = 5) -> None:
        pass

    def __enter__(self) -> Link:
        return self

    def __exit__(self, *a: object) -> None:
        pass

    def send(self, line: str) -> str:
        return "armed"


class Inline:
    """threading.Thread that runs its work when started, so the test sees what it did."""

    def __init__(self, target: Any, name: str = "", daemon: bool = False) -> None:
        self.target = target

    def start(self) -> None:
        self.target()


def real_log_out(f: Frame) -> None:
    f.chain_log_out = part.ChainMixin.chain_log_out.__get__(f)
    f.chain_log = lambda line, speak=False: None


@pytest.fixture
def stand_ins(monkeypatch: pytest.MonkeyPatch) -> None:
    SeenBot.made = []
    monkeypatch.setattr(bot_module, "Bot", SeenBot)
    monkeypatch.setattr(part, "AgentLink", Link)
    monkeypatch.setattr(part.threading, "Thread", Inline)
    monkeypatch.setattr(settings, "load_profile", lambda key: {})


@pytest.mark.usefixtures("stand_ins")
def test_stopping_the_chain_ends_the_log_out_going_on(later: list[Any],  # noqa: F811
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    stopped_during: list[bool] = []

    def log_out(bot: SeenBot) -> str | None:
        f.cancel_chain()                          # the player presses Stop while the character is leaving
        stopped_during.append(bot.stop_event.is_set())
        return None
    monkeypatch.setattr(logout, "log_out", log_out)
    chain.save([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid")], "stay")
    f = Frame(B)                                  # the other character is in the game: it is logged out first
    real_log_out(f)
    f.start_chain()
    later.pop(0)()
    assert f.chain_state is None and len(SeenBot.made) == 1
    assert stopped_during == [True]


@pytest.mark.usefixtures("stand_ins")
def test_a_log_out_that_is_not_stopped_keeps_going(later: list[Any],  # noqa: F811
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[bool] = []
    monkeypatch.setattr(logout, "log_out", lambda bot: seen.append(bot.stop_event.is_set()))
    chain.save([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid")], "stay")
    f = Frame(B)
    real_log_out(f)
    f.start_chain()
    later.pop(0)()
    assert seen == [False] and f.chain_state is not None


def test_each_chain_has_its_own_stop(later: list[Any]) -> None:  # noqa: F811
    f = going(later)
    first = f.chain_state
    assert first is not None and not first.stop.is_set()
    f.cancel_chain()
    assert first.stop.is_set()
    f.runs.clear()
    f.start_chain()
    assert f.chain_state is not None and not f.chain_state.stop.is_set()      # a new chain isn't born stopped


# ----------------------------------------------------------------- the agent and the update wait for every bot
class Window:
    """What reinstall_agent and install_update look at."""
    destroyed = False
    updating = False

    def __init__(self, **fields: Any) -> None:
        self.runs: dict[int, Any] = {}
        self.said: list[str] = []
        self.downloads: list[Any] = []
        for k, v in fields.items():
            setattr(self, k, v)

    def say(self, text: str, *a: Any) -> None:
        self.said.append(text)

    bots_going = editing.EditingMixin.bots_going
    reinstall_agent = editing.EditingMixin.reinstall_agent
    install_update = updates.UpdatesMixin.install_update
    _update_checked = updates.UpdatesMixin._update_checked  # pyright: ignore[reportPrivateUsage]

    def _download_update(self, rel: Any) -> None:
        self.downloads.append(rel)


@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch, update_inline: None) -> list[str]:
    shown: list[str] = []
    monkeypatch.setattr(editing, "error", lambda parent, message, title=None: shown.append(message))
    monkeypatch.setattr(updates, "error", lambda parent, message, title=None: shown.append(message))
    monkeypatch.setattr(editing, "ask_ok", lambda *a, **k: shown.append("asked") or False)
    monkeypatch.setattr(updates, "ask_ok", lambda *a, **k: shown.append("asked") or False)
    monkeypatch.setattr(updates.updater, "frozen", lambda: True)
    monkeypatch.setattr(updates.updater, "preflight", lambda rel: None)     # (hashes the whole copy)
    monkeypatch.setattr(updates.agentfix, "running_pids", lambda *a, **k: [])
    monkeypatch.setattr(editing.agentfix, "running_pids", lambda *a, **k: [])
    return shown


BUSY = {
    "a run": {"runs": {7: object()}},
    "a chain between two runs": {"chain_state": chain.State(7, [], "stay")},
    "a transfer between its halves": {"transfer_job": object()},
    "a lost run waiting to carry on": {"carry_queue": [object()]},
}


@pytest.mark.parametrize("busy", list(BUSY))
def test_the_agent_is_not_reinstalled_while_any_bot_is_going(told: list[str], busy: str) -> None:
    Window(**BUSY[busy]).reinstall_agent("C:/Games/Mist World", "an old agent")
    assert len(told) == 1 and "Stop every running bot" in told[0]


@pytest.mark.parametrize("busy", list(BUSY))
def test_an_update_is_not_started_while_any_bot_is_going(told: list[str], busy: str) -> None:
    from test_built_copy import REL
    Window(**BUSY[busy]).install_update(REL)
    assert told == ["Stop every running bot first, then update."]


def test_with_no_bot_going_the_agent_and_the_update_go_on_to_their_question(told: list[str]) -> None:
    from test_built_copy import REL
    Window().reinstall_agent("C:/Games/Mist World", "an old agent")
    assert told == ["asked"]
    w = Window()
    w.install_update(REL)
    assert w.downloads == [REL] and told == ["asked"]           # (no game open: it goes straight to the download)
