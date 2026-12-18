"""agent/build_agent.py writes the jar a game loads: never half of it, and never over one a game has open.

javac is not run (the build step is replaced by one that leaves a class file), so these need no JDK.
"""

from __future__ import annotations

import importlib.util
import os
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_agent_under_test", ROOT / "agent" / "build_agent.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def build(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    module = load()
    folder = tmp_path / "build"
    monkeypatch.setattr(module, "BUILD", str(folder))
    monkeypatch.setattr(module, "SRC", str(tmp_path / "src"))
    monkeypatch.setattr(module, "javac", lambda: "javac")

    def compile_to_build(_command: list[str]) -> None:
        classes = folder / "unclefarmer" / "agent"
        classes.mkdir(parents=True, exist_ok=True)
        (classes / "One.class").write_bytes(b"one")
        (classes / "Two.class").write_bytes(b"two")

    monkeypatch.setattr(module.subprocess, "check_call", compile_to_build)
    return module


def old_jar(path: Path) -> bytes:
    with zipfile.ZipFile(path, "w") as jar:
        jar.writestr("old.txt", "the jar a game has loaded")
    return path.read_bytes()


def test_the_jar_is_built(build: ModuleType, tmp_path: Path):
    jar = tmp_path / "out" / "agent.jar"
    build.main([str(jar)])
    with zipfile.ZipFile(jar) as made:
        assert "META-INF/MANIFEST.MF" in made.namelist()
        assert "unclefarmer/agent/One.class" in made.namelist()
    assert not Path(str(jar) + ".part").exists()


def test_a_build_that_stops_half_way_leaves_the_old_jar_whole(build: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    jar = tmp_path / "agent.jar"
    before = old_jar(jar)
    real = zipfile.ZipFile.write
    written: list[str] = []

    def stops_on_the_second(self: zipfile.ZipFile, filename: Any, *args: Any, **kwargs: Any) -> None:
        written.append(str(filename))
        if len(written) == 2:
            raise OSError("the disk is full")
        real(self, filename, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "write", stops_on_the_second)
    with pytest.raises(OSError):
        build.main([str(jar)])
    assert jar.read_bytes() == before, "the jar a running game reads is the one it had"
    assert not Path(str(jar) + ".part").exists(), "and no half-written file is left beside it"


def test_a_jar_a_game_has_open_is_left_alone(build: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    jar = tmp_path / "agent.jar"
    before = old_jar(jar)

    def in_use(_source: Any, _target: Any) -> None:
        raise PermissionError("another process has the file open")

    monkeypatch.setattr(os, "replace", in_use)
    with pytest.raises(SystemExit) as stopped:
        build.main([str(jar)])
    assert "close every game" in str(stopped.value)
    assert jar.read_bytes() == before
    assert not Path(str(jar) + ".part").exists()
