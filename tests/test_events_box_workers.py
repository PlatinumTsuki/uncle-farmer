"""What a bot says while the chain or the arnebia transfer logs a character out reaches the window
as an event (the box "Speak important events with NVDA" decides), not as an answer to a key."""

from __future__ import annotations

from typing import Any, cast

import pytest

wx = pytest.importorskip("wx")

from unclefarmer.gui.mainparts import chain as chain_part  # noqa: E402
from unclefarmer.gui.mainparts import transfer as transfer_part  # noqa: E402


class Window:
    """Just what the log lines use: the window's say(), which tells an event from an answer."""

    def __init__(self) -> None:
        self.said: list[tuple[str, bool]] = []

    def say(self, text: str, run: Any = None, event: bool = False) -> None:
        self.said.append((text, event))


@pytest.mark.parametrize("log", [chain_part.ChainMixin.chain_log, transfer_part.TransferMixin.transfer_log])
@pytest.mark.parametrize("speak", [True, False])
def test_a_line_a_bot_reports_while_logging_out_is_an_event(monkeypatch: pytest.MonkeyPatch, log: Any,
                                                            speak: bool) -> None:
    def call_now(function: Any, *args: Any) -> None:
        function(*args)

    monkeypatch.setattr(wx, "CallAfter", call_now)
    window = Window()
    log(cast(Any, window), "Logging out", speak)
    assert window.said == [("Logging out", True)]
