"""The self-test's game agent check: a real jar, and a report that can always be written."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from conftest import returning
from unclefarmer import paths, selftest


def jar(path: Path, manifest: bytes | None, classes: int) -> str:
    with zipfile.ZipFile(path, "w") as z:
        if manifest is not None:
            z.writestr("META-INF/MANIFEST.MF", manifest)
        for i in range(classes):
            z.writestr("unclefarmer/agent/C%d.class" % i, b"\xca\xfe")
    return str(path)


def test_a_good_jar_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "AGENT_JAR", jar(tmp_path / "a.jar", b"Premain-Class: x.Y\r\n", 2))
    assert "2 classes" in selftest._agent()  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize("content", [b"", b"not a zip at all"])
def test_a_file_that_is_not_a_jar_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: bytes) -> None:
    bad = tmp_path / "a.jar"
    bad.write_bytes(content)
    monkeypatch.setattr(paths, "AGENT_JAR", str(bad))
    with pytest.raises(RuntimeError):
        selftest._agent()  # pyright: ignore[reportPrivateUsage]


def test_a_jar_java_cannot_load_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, manifest, classes in (("a", None, 3), ("b", b"Manifest-Version: 1.0\r\n", 3), ("c", b"Premain-Class: x.Y\r\n", 0)):
        monkeypatch.setattr(paths, "AGENT_JAR", jar(tmp_path / (name + ".jar"), manifest, classes))
        with pytest.raises(RuntimeError):
            selftest._agent()  # pyright: ignore[reportPrivateUsage]


def test_a_report_that_cannot_be_written_fails_the_run_without_a_traceback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                         capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(selftest, "checks", returning([]))
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert selftest.run(str(blocker / "report.json")) == 2      # its "folder" is a file
    assert "can't write the report" in capsys.readouterr().err


def test_the_report_folder_is_made(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(selftest, "checks", returning([]))
    assert selftest.run(str(tmp_path / "new" / "report.json")) == 0
    assert (tmp_path / "new" / "report.json").exists()
