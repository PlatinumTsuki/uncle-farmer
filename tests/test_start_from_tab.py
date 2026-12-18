"""F5 and the Run menu's Start: the plan highlighted on the Plans tab, else the Bot tab's own choice."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from unclefarmer.gui.mainparts.runs import RunsMixin


def window(tab: int, listed: tuple[str, str] | None) -> tuple[Any, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []

    def start(**kw: Any) -> str | None:
        calls.append(kw)
        return None

    return SimpleNamespace(nb=SimpleNamespace(GetSelection=lambda: tab), listed_item=lambda: listed, start=start), calls


def test_on_the_plans_tab_start_runs_the_highlighted_plan() -> None:
    w, calls = window(1, ("plan", "Night"))
    RunsMixin.start_from_tab(w)
    assert calls == [{"item": ("plan", "Night")}]


def test_on_the_bot_tab_start_leaves_the_choice_to_the_bot_tab() -> None:
    w, calls = window(0, ("plan", "Night"))
    RunsMixin.start_from_tab(w)
    assert calls == [{"item": None}]


def test_on_the_log_tab_too() -> None:
    w, calls = window(2, ("plan", "Night"))
    RunsMixin.start_from_tab(w)
    assert calls == [{"item": None}]


def test_with_nothing_highlighted_on_the_plans_tab_the_bot_tab_decides() -> None:
    w, calls = window(1, None)
    RunsMixin.start_from_tab(w)
    assert calls == [{"item": None}]
