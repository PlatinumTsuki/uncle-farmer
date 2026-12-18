"""The chain's two files are written whole or not at all: a cut in the middle of a write leaves the
old file, never an empty or half one (a half-written chain.json read as an empty chain, and the
day's marks lost made every character farm again)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, cast

import pytest

from unclefarmer import paths
from unclefarmer.engine import chain

ROWS = [chain.Row("Ann", "plan", "Night"), chain.Row("Bob", "autopilot")]


@pytest.fixture(autouse=True)
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chain, "CHAIN_FILE", str(tmp_path / "chain.json"))
    monkeypatch.setattr(paths, "PROFILES", str(tmp_path / "profiles"))
    os.makedirs(paths.PROFILES)


def leftovers() -> list[str]:
    return sorted(n for n in os.listdir(os.path.dirname(chain.CHAIN_FILE)) if n.endswith(".tmp"))


def test_a_chain_save_that_fails_halfway_leaves_the_old_chain() -> None:
    chain.save(ROWS, "close")
    broken = [chain.Row("Ann", "plan", "Night"), chain.Row(cast(Any, {1, 2}), "autopilot")]
    with pytest.raises(TypeError):
        chain.save(broken, "stay")
    assert chain.load() == (ROWS, "close")
    assert leftovers() == []


def test_the_day_s_marks_survive_a_write_that_fails_halfway() -> None:
    chain.mark("Ann", 0.0)
    with pytest.raises(TypeError):
        chain._write({"Ann": {"spare": cast(Any, {1, 2})}})            # pyright: ignore[reportPrivateUsage]
    assert set(chain.done_today()) == {"Ann"}


def test_the_chain_is_written_the_way_it_always_was() -> None:
    chain.save(ROWS, "close")
    with open(chain.CHAIN_FILE, encoding="utf-8") as f:
        text = f.read()
    assert text.startswith('{\n  "format": 1,\n  "end": "close",\n  "rows": [\n    {\n      "profile": "Ann"')
    assert chain.load() == (ROWS, "close")
    assert leftovers() == []


def test_a_busy_file_is_waited_for_not_taken_for_an_empty_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    chain.save(ROWS, "stay")
    real: Any = open
    tries = [0]

    def busy(path: Any, *a: Any, **k: Any) -> Any:
        if str(path) == chain.CHAIN_FILE and tries[0] < 2:
            tries[0] += 1
            error = PermissionError(13, "sharing violation")
            error.winerror = 32                                           # type: ignore[attr-defined]
            raise error
        return real(path, *a, **k)
    monkeypatch.setattr("builtins.open", busy)
    assert chain.load() == (ROWS, "stay") and tries[0] == 2
