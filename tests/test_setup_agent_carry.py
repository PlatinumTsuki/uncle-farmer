# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""Settings, Install and Remove: a lost run waiting for its game to carry on counts as a running bot
(Stop every bot cancels it), as a chain or a transfer between two runs does."""

from __future__ import annotations

from typing import Any

import pytest

wx = pytest.importorskip("wx")

from test_setup_agent import Calls, calls, press, settings_window, top  # noqa: E402,F401  # pyright: ignore[reportUnusedImport]


@pytest.mark.parametrize("field, waiting", [("carry_queue", [("Hero", {}, ("plan", "Mermaid"), 0.0)]),
                                            ("carry_closing", {"Hero"})])
def test_a_lost_run_waiting_to_carry_on_counts_as_running(top: Any, calls: Calls,  # noqa: F811
                                                          monkeypatch: pytest.MonkeyPatch, field: str,
                                                          waiting: Any) -> None:
    frame = settings_window(top, **{field: waiting})
    try:
        press(monkeypatch, "on_remove")
        frame.open_setup()
        assert calls.removed == [] and len(calls.errors) == 1
    finally:
        frame.Destroy()


def test_nothing_waiting_to_carry_on_leaves_install_and_remove_free(top: Any, calls: Calls,  # noqa: F811
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    frame = settings_window(top, carry_queue=[], carry_closing=set())
    try:
        press(monkeypatch, "on_remove")
        frame.open_setup()
        assert calls.removed == ["C:/Games/Mist World"] and calls.errors == []
    finally:
        frame.Destroy()
