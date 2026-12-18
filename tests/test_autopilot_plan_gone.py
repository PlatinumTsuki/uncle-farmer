# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""The Autopilot day when the plan it farms with is gone: never the best map instead, without a word.

A character set to "one script of the day" whose script isn't written yet got `farm map=best` when
its plan had been deleted (or couldn't be read), in a chain as in the Autopilot window. It now has
nothing to run, as the same choice with the Triggers lists already had."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import paths, settings
from unclefarmer.engine import autopilot, chain
from unclefarmer.engine.plan import script_path
from unclefarmer.gui.mainparts import chain as part

HERO = "Hero\x1fS1\x1f1"


def profile(**kw: Any) -> dict[str, Any]:
    p = dict(settings.PROFILE_DEFAULTS)
    p.update(kw)
    return p


def test_a_day_script_not_written_yet_doesn_t_farm_the_best_map_for_a_plan_that_is_gone() -> None:
    p = profile(autopilot_how="script", autopilot_plan="plan:gone")
    assert autopilot.item_for(p, "Hero", None) is None
    assert not os.path.exists(script_path(autopilot.DAY_SCRIPT % "Hero"))


def test_the_script_of_the_day_already_written_still_runs_without_its_plan() -> None:
    p = profile(autopilot_how="script", autopilot_plan="plan:gone")
    with open(script_path(autopilot.DAY_SCRIPT % "Hero"), "w", encoding="utf-8") as f:
        f.write("# mine\nfarm map=1503\n")
    assert autopilot.item_for(p, "Hero", None) == ("script", autopilot.DAY_SCRIPT % "Hero")


def test_the_best_map_choice_still_writes_its_day() -> None:
    p = profile(autopilot_how="script", autopilot_farm="best")
    assert autopilot.item_for(p, "Hero", None) == ("script", autopilot.DAY_SCRIPT % "Hero")
    with open(script_path(autopilot.DAY_SCRIPT % "Hero"), encoding="utf-8") as f:
        assert "farm map=best" in f.read()


def test_no_plan_ever_chosen_gives_nothing_to_run_in_script_mode_too() -> None:
    assert autopilot.item_for(profile(autopilot_how="script", autopilot_plan=""), "Hero", None) is None


def short(key: str) -> str:
    return key.split("\x1f")[0]


class Frame:
    def __init__(self) -> None:
        self.items: list[tuple[str, str]] = []
        self.refilled = 0

    def fill_runs(self) -> None:
        self.refilled += 1
        self.items = [("script", n) for n in sorted(os.path.splitext(f)[0] for f in os.listdir(paths.SCRIPTS))]


def test_a_chain_row_whose_autopilot_plan_is_gone_has_nothing_to_run(monkeypatch: pytest.MonkeyPatch,
                                                                     tmp_path: Path) -> None:
    monkeypatch.setattr(settings, "profile_display", short)
    settings.save_profile(HERO, profile(autopilot_how="script", autopilot_plan="plan:gone"))
    f = Frame()
    assert part.ChainMixin.chain_item(f, chain.Row(HERO, "autopilot")) is None     # type: ignore[arg-type]
    assert os.listdir(paths.SCRIPTS) == []                 # no best-map day written behind its back
