# pyright: reportPrivateUsage=false
"""Uncle Farmer in a folder whose name has [ ] ? or * ("Uncle Farmer [test]"): the folder is a path, never a
search pattern, wherever the program looks for its own files."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from unclefarmer import link, native, paths, report


@pytest.fixture
def odd(tmp_path: Path) -> Path:
    folder = tmp_path / "Uncle Farmer [test] (1)"
    folder.mkdir()
    return folder


def test_a_game_is_found_when_the_run_folder_has_brackets(odd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = odd / "agent" / "run"
    run.mkdir(parents=True)
    (run / "agent.4242.port").write_text("17311 4242 secret", encoding="utf-8")
    def alive(pid: int) -> bool:
        return pid == 4242
    monkeypatch.setattr(link, "_alive", alive)
    assert link.agents(str(run)) == [(17311, 4242, "secret")]
    monkeypatch.setattr(paths, "AGENT_RUN", str(run))
    assert link.agents() == [(17311, 4242, "secret")]


def test_the_routing_dll_of_a_release_is_found_in_a_folder_with_brackets(odd: Path) -> None:
    (odd / ("_routing-aaa" + native.EXT)).write_bytes(b"")
    found = native.dll_path(source=str(odd / "routing.c"), folder=str(odd))
    assert found is not None and found.endswith("_routing-aaa" + native.EXT)


@pytest.mark.skipif(sys.platform == "win32", reason="a file name cannot hold a star or a question mark on Windows")
def test_a_star_in_the_folder_name_is_no_pattern(tmp_path: Path) -> None:
    folder = tmp_path / "x*y"
    folder.mkdir()
    (folder / ("_routing-bbb" + native.EXT)).write_bytes(b"")
    (tmp_path / "xzzy").mkdir()
    (tmp_path / "xzzy" / ("_routing-ccc" + native.EXT)).write_bytes(b"")
    found = native.dll_path(source=str(folder / "routing.c"), folder=str(folder))
    assert found is not None and found.endswith("_routing-bbb" + native.EXT)


def test_the_report_holds_the_agent_logs_profiles_and_plans_of_a_folder_with_brackets(
        odd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = odd / "agent" / "run"
    (run / "archive").mkdir(parents=True)
    (run / "agent.7.log").write_text("a game\n", encoding="utf-8")
    (run / "archive" / "agent.7.20261201-100000.log").write_text("rolled\n", encoding="utf-8")
    profiles, plans = odd / "profiles [a]", odd / "plans [b]"
    profiles.mkdir()
    plans.mkdir()
    (profiles / "Hero--S1--1.json").write_text("{}", encoding="utf-8")
    (plans / "Walk.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(paths, "AGENT_RUN", str(run))
    monkeypatch.setattr(paths, "PROFILES", str(profiles))
    monkeypatch.setattr(paths, "PLANS", str(plans))
    monkeypatch.setattr(paths, "SCRIPTS", str(odd / "scripts"))
    monkeypatch.setattr(paths, "LOGS", str(odd / "logs"))
    monkeypatch.setattr(paths, "SETTINGS", str(odd / "settings.json"))
    names = {name for _path, name in report.files_for(3650, now=os.path.getmtime(run / "agent.7.log"))}
    assert {"agent/agent.7.log", "agent/archive/agent.7.20261201-100000.log", "profiles/Hero--S1--1.json",
            "plans/Walk.json"} <= names
