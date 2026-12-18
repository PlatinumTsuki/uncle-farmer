"""release.py: a stable release is checked as CI checks a build before anything goes to GitHub."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import release
from conftest import returning


@pytest.fixture
def steps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """release.main() with the build, the zip and GitHub stood in; what runs is written down."""
    ran: list[str] = []
    options = release.Options(version="9.9.9", notes="n", notes_file=None, draft=False, local=False,
                              no_check=False, full=False)
    zip_path = tmp_path / "UncleFarmer-9.9.9.zip"
    zip_path.write_bytes(b"zip")

    def make_zip(v: str, path: str | None = None) -> str:
        ran.append("zip")
        return str(zip_path)

    def publish(a: release.Options, v: str, path: str) -> None:
        ran.append("published")

    def build_main(full: bool = False) -> None:
        ran.append("built")
    monkeypatch.setattr(release, "_args", returning(options))
    monkeypatch.setattr(release, "_checked_version", returning("9.9.9"))
    monkeypatch.setattr(release, "set_version", returning(None))
    monkeypatch.setattr(release.updater, "write_build", returning(""))
    monkeypatch.setattr(release, "make_zip", make_zip)
    monkeypatch.setattr(release, "_publish", publish)
    monkeypatch.setattr(release, "ROOT", str(tmp_path))
    build = SimpleNamespace(main=build_main, REQUIRED=("UncleFarmer.exe",))
    monkeypatch.setitem(sys.modules, "build_exe", build)
    return ran


def stand_in_ci_build(monkeypatch: pytest.MonkeyPatch, ran: list[str], missing: list[str] | None = None,
                      fails: bool = False) -> None:
    def verify_zip(path: str, required: Any) -> list[str]:
        ran.append("verified")
        return missing or []

    def smoke_test(path: str, work: str) -> dict[str, Any]:
        ran.append("self-test")
        if fails:
            raise SystemExit(1)
        return {}
    monkeypatch.setitem(sys.modules, "ci_build", SimpleNamespace(verify_zip=verify_zip, smoke_test=smoke_test))


def test_a_release_is_verified_and_self_tested_before_it_is_published(
        steps: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    stand_in_ci_build(monkeypatch, steps)
    release.main()
    assert steps == ["built", "zip", "verified", "self-test", "published"]


def test_a_zip_that_fails_its_self_test_is_never_published(steps: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    stand_in_ci_build(monkeypatch, steps, fails=True)
    with pytest.raises(SystemExit):
        release.main()
    assert "published" not in steps


def test_a_zip_missing_a_required_file_is_never_published(steps: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    stand_in_ci_build(monkeypatch, steps, missing=["bootstrap.exe"])
    with pytest.raises(SystemExit, match="bootstrap.exe"):
        release.main()
    assert "self-test" not in steps and "published" not in steps


def test_a_local_build_is_checked_too(steps: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "dist").mkdir()
    options = release.Options(version="9.9.9", notes=None, notes_file=None, draft=False, local=True,
                              no_check=True, full=False)
    monkeypatch.setattr(release, "_args", returning(options))
    monkeypatch.setattr(release, "_clear_dist", returning(None))
    stand_in_ci_build(monkeypatch, steps)
    release.main()
    assert steps == ["built", "zip", "verified", "self-test"]
