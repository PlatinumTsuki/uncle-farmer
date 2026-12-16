# pyright: reportPrivateUsage=false
"""What names a keyboard profile is read the way the scripts are read, and one place that can't be read
doesn't take the others out of the warning."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from unclefarmer import schedule, settings
from unclefarmer.engine import chain, plan as plans, uses

HERO = "Hero\x1fS1\x1f1"


def short(key: str) -> str:
    return key.split("\x1f")[0]


@pytest.fixture(autouse=True)
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(schedule, "SCHEDULES", str(tmp_path / "schedules.json"))
    monkeypatch.setattr(chain, "CHAIN_FILE", str(tmp_path / "chain.json"))
    monkeypatch.setattr(settings, "profile_display", short)


def write_script(name: str, text: str) -> None:
    with open(plans.script_path(name), "w", encoding="utf-8") as f:
        f.write(text)


@pytest.mark.parametrize("line", [
    "keyboard_profile 'Mounts'",
    "keyboard_profile Mounts",
    "keyboard_profile \"Mounts\" # for the ride",
    "keyboard_profile Mounts#for the ride",
    "keyboard_profile\t'Mounts'",
    "    Keyboard_Profile   'Mounts'   ",
])
def test_a_script_line_is_read_as_the_script_reads_it(line: str) -> None:
    write_script("Morning", "farm\n" + line + "\n")
    assert uses.of("keyboard", "Mounts") == ["the script Morning"]


@pytest.mark.parametrize("line", [
    "# keyboard_profile 'Mounts'",
    "keyboard_profile 'Mounts and more'",
    "keyboard_profile 'Mounts' 'More'",
    "say keyboard_profile 'Mounts'",
    "keyboard_profile '# Mounts'",
])
def test_a_script_line_that_doesn_t_apply_the_profile_isn_t_counted(line: str) -> None:
    write_script("Morning", line + "\n")
    assert uses.of("keyboard", "Mounts") == []


def test_the_script_reads_those_lines_the_same_way() -> None:
    """The lines the warning counts are lines the script runs as the profile (not a guess of ours)."""
    from unclefarmer.engine import script
    for line in ("keyboard_profile \"Mounts\" # for the ride", "Keyboard_Profile\t'Mounts'"):
        body, _subs, _stop = script.parse(line + "\n")
        assert body[0].opts["name"] == "Mounts"


def test_a_place_that_can_t_be_read_leaves_the_others_in_the_warning(monkeypatch: pytest.MonkeyPatch,
                                                                       allow_ignored_failures: None) -> None:
    sched = schedule.Scheduler(schedule.SCHEDULES)
    sched.add({"item": "plan:Night", "character": HERO, "repeat": schedule.DAILY, "time": "06:30", "date": "",
               "days": [], "enabled": True}, dt.datetime(2026, 12, 1, 10, 0))
    chain.save([chain.Row(HERO, "plan", "Night")], "stay")

    def broken(_name: str) -> list[str]:
        raise RuntimeError("unreadable")

    monkeypatch.setattr(uses, "_autopilot_days", broken)
    lines = uses.of("plan", "Night")
    assert len(lines) == 2 and any("schedule" in x for x in lines) and any("chain" in x for x in lines)
