# pyright: reportPrivateUsage=false
# White-box tests: they call __main__'s and startcheck's helpers directly.
"""The built Uncle Farmer started from inside a zip (a temporary folder) or from a folder it can't write in
says so at once, in a message box, before it writes anything there (startcheck.py). From a temporary folder
it then closes."""

from __future__ import annotations

import gettext
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import ROOT, failing, returning
from unclefarmer import __main__ as start, jsonio, selftest, startcheck


@pytest.fixture
def temp_is(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Windows' temporary folders as these tests want them: one folder, in TEMP."""
    temp = tmp_path / "Temp"
    temp.mkdir()
    monkeypatch.setenv("TEMP", str(temp))
    for name in ("TMP", "LOCALAPPDATA", "SystemRoot"):
        monkeypatch.delenv(name, raising=False)
    return temp


def test_a_folder_inside_a_temporary_folder_is_temporary(temp_is: Path, tmp_path: Path) -> None:
    inside = temp_is / "Temp1_Uncle Farmer.zip" / "Uncle Farmer"
    inside.mkdir(parents=True)
    assert startcheck.temporary(str(inside)) and startcheck.temporary(str(temp_is))
    beside = tmp_path / "Temporary games" / "Uncle Farmer"           # a name that only begins like it
    beside.mkdir(parents=True)
    assert not startcheck.temporary(str(beside))


def test_the_usual_temporary_folders_are_all_looked_at(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in ("TEMP", "TMP"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setenv("SystemRoot", str(tmp_path / "Windows"))
    assert startcheck.temporary(str(tmp_path / "Local" / "Temp" / "7zO1234"))
    assert startcheck.temporary(str(tmp_path / "Windows" / "Temp" / "x"))
    assert not startcheck.temporary(str(tmp_path / "Local" / "Programs" / "Uncle Farmer"))


def test_a_whole_drive_named_as_temporary_flags_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in ("TMP", "LOCALAPPDATA", "SystemRoot"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TEMP", os.path.splitdrive(str(tmp_path))[0] + os.sep)
    assert not startcheck.temporary(str(tmp_path / "Uncle Farmer"))


def test_a_folder_is_writable_when_a_file_can_be_made_there(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert startcheck.writable(str(tmp_path)) and list(tmp_path.iterdir()) == []     # nothing left behind
    assert not startcheck.writable(str(tmp_path / "not there"))
    (tmp_path / (".write-test-%d" % os.getpid())).write_bytes(b"")
    assert startcheck.writable(str(tmp_path))                                       # one left by a crash

    def refused(*_a: object) -> int:
        raise PermissionError(13, "denied")
    monkeypatch.setattr(startcheck.os, "open", refused)
    assert not startcheck.writable(str(tmp_path))


def test_from_the_source_nothing_is_looked_at(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setattr(startcheck, "temporary", failing("the source is not looked at"))
    assert startcheck.app_folder() is None and startcheck.warning() is None


def test_a_built_copy_looks_at_its_exes_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Uncle Farmer" / "python.exe"))
    assert startcheck.app_folder() == str(tmp_path / "Uncle Farmer")


def test_the_warning_names_the_trouble_and_the_folder(temp_is: Path, tmp_path: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(startcheck, "_windows_language", returning("en_US"))
    zipped = temp_is / "Uncle Farmer"
    zipped.mkdir()
    found = startcheck.warning(str(zipped))
    assert found is not None
    text, close = found
    assert "inside a zip file" in text and "it will now close" in text and text.endswith(str(zipped))
    # ... and what was already saved there is to be taken along
    assert "copy the settings.json file and the profiles, plans and scripts folders" in text
    assert close and list(zipped.iterdir()) == []             # said before anything is written there

    fine = tmp_path / "Documents" / "Uncle Farmer"
    fine.mkdir(parents=True)
    assert startcheck.warning(str(fine)) is None and list(fine.iterdir()) == []
    monkeypatch.setattr(startcheck, "writable", returning(False))
    found = startcheck.warning(str(fine))
    assert found is not None
    text, close = found
    assert "can't write in its own folder" in text and text.endswith(str(fine))
    assert "profiles and plans" not in text                   # (the whole folder is to be moved, as said)
    assert not close                                          # a folder it can't write in: it goes on


def test_it_speaks_the_players_language(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(startcheck, "_windows_language", returning("ur_PK"))
    shutil.copytree(os.path.join(ROOT, "lang", "ur"), tmp_path / "lang" / "ur")
    assert startcheck._translator(str(tmp_path))("Settings") == "Tarteeb"       # Windows' language
    jsonio.save(str(tmp_path / "settings.json"), {"language": "en"})
    assert startcheck._translator(str(tmp_path))("Settings") == "Settings"      # the player's choice first
    (tmp_path / "settings.json").write_text("not json", encoding="utf-8")
    assert startcheck._translator(str(tmp_path))("Settings") == "Tarteeb"
    jsonio.save(str(tmp_path / "settings.json"), {"language": "xx"})            # no such catalog: English
    assert startcheck._translator(str(tmp_path))("Settings") == "Settings"


def test_a_damaged_catalog_speaks_english(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    jsonio.save(str(tmp_path / "settings.json"), {"language": "fr"})

    def broken(*_a: object, **_kw: object) -> gettext.GNUTranslations:
        raise LookupError("unknown charset")
    monkeypatch.setattr(startcheck.gettext, "translation", broken)
    assert startcheck._translator(str(tmp_path))("Settings") == "Settings"


def test_the_check_brings_in_nothing_that_writes() -> None:
    """Importing paths makes the app's folders: the check mustn't import it."""
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import unclefarmer.startcheck; "
            "print('unclefarmer.paths' in sys.modules, 'unclefarmer.i18n' in sys.modules)")
    done = subprocess.run([sys.executable, "-c", code, ROOT], capture_output=True, text=True, check=True)
    assert done.stdout.split() == ["False", "False"]


def test_the_warning_goes_in_a_box_and_the_start_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    boxes: list[tuple[str, int]] = []

    def box(text: str, icon: int = 0x10) -> None:
        boxes.append((text, icon))
    monkeypatch.setattr(start, "_message_box", box)
    monkeypatch.setattr(startcheck, "warning", returning(("Move it", False)))
    start._check_folder()
    monkeypatch.setattr(startcheck, "warning", returning(None))
    start._check_folder()
    assert boxes == [("Move it", 0x10030)]


def test_from_a_temporary_folder_uncle_farmer_closes_once_the_box_is_closed(
        temp_is: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole start of a built copy run from a temporary folder: the box, then the end, and nothing of
    the app is started or written there."""
    folder = temp_is / "Temp1_Uncle Farmer.zip" / "Uncle Farmer"
    folder.mkdir(parents=True)
    boxes: list[str] = []

    def box(text: str, icon: int = 0x10) -> None:
        boxes.append(text)
    monkeypatch.setattr(start, "_message_box", box)
    monkeypatch.setattr(startcheck, "_windows_language", returning("en_US"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(folder / "python.exe"))
    monkeypatch.setattr(sys, "argv", ["UncleFarmer.exe"])
    monkeypatch.setattr(start, "_check_updates_state", failing("nothing goes on after the box"))
    monkeypatch.setattr(start, "_start_logged", failing("nothing goes on after the box"))
    with pytest.raises(SystemExit) as ended:
        start.main()
    assert ended.value.code == 0 and len(boxes) == 1 and "it will now close" in boxes[0]
    assert list(folder.iterdir()) == []


@pytest.mark.usefixtures("allow_ignored_failures")
def test_a_look_that_fails_does_not_stop_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> str:
        raise OSError("odd path")
    monkeypatch.setattr(startcheck, "warning", broken)
    monkeypatch.setattr(start, "_message_box", failing("nothing to say"))
    start._check_folder()


def test_the_folder_is_looked_at_before_the_rest_of_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    class Looked(Exception):
        pass

    def look() -> None:
        raise Looked
    monkeypatch.setattr(start, "_check_folder", look)
    monkeypatch.setattr(sys, "argv", ["UncleFarmer.exe"])
    with pytest.raises(Looked):
        start.main()


def test_a_self_test_shows_no_box(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(start, "_check_folder", failing("no box in CI"))
    monkeypatch.setattr(selftest, "run", returning(0))
    monkeypatch.setattr(sys, "argv", ["UncleFarmer.exe", "--self-test", str(tmp_path / "report.json")])
    with pytest.raises(SystemExit):
        start.main()
