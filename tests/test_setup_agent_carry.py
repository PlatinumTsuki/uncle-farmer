# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""Settings, Install and Remove: with nothing waiting to carry on, both are free (what a bot, a chain, a
transfer or a waiting run changes is covered in test_setup_agent)."""

from __future__ import annotations

from typing import Any

import pytest

wx = pytest.importorskip("wx")

from test_setup_agent import Calls, calls, press, settings_window, top  # noqa: E402,F401  # pyright: ignore[reportUnusedImport]


def test_nothing_waiting_to_carry_on_leaves_install_and_remove_free(top: Any, calls: Calls,  # noqa: F811
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    frame = settings_window(top, carry_queue=[], carry_closing=set())
    try:
        press(monkeypatch, "on_remove")
        frame.open_setup()
        assert calls.removed == ["C:/Games/Mist World"] and calls.errors == []
    finally:
        frame.Destroy()
