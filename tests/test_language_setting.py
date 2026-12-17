# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""The language choice in Settings: a catalog that is gone is not silently replaced by English, and the
restart message is written in the language the player is still reading."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from unclefarmer import catalog, i18n, paths  # noqa: E402
from unclefarmer.gui.mainparts import editing  # noqa: E402


@pytest.fixture(autouse=True)
def english_again() -> Iterator[None]:
    i18n.load("en")
    yield
    i18n.load("en")


def test_the_restart_message_is_in_the_language_still_on_screen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    catalog.compile_catalog(str(tmp_path), "ru", {"language": "ru", "x-language-name": "Русский"},
                            [("Restart Uncle Farmer to switch the language.", "Перезапустите Uncle Farmer.")])
    shown: list[str] = []

    class FakeSetup:
        def __init__(self, parent: Any, s: dict[str, Any], going: Any) -> None:
            self.s = s
            self.installed_folder = ""

        def __enter__(self) -> FakeSetup:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def ShowModal(self) -> int:
            return wx.ID_OK

        def apply(self) -> None:
            self.s["language"] = "ru"

    monkeypatch.setattr(editing, "SetupDialog", FakeSetup)
    monkeypatch.setattr(editing, "save_file", lambda *a, **k: True)
    monkeypatch.setattr(editing, "info", lambda parent, message, title=None: shown.append(message))
    frame = SimpleNamespace(s={"language": "en"}, bots_going=lambda: False, check_updates=lambda: None)
    editing.EditingMixin.open_setup(frame)       # type: ignore[arg-type]
    assert shown == ["Restart Uncle Farmer to switch the language."]
    assert i18n._("Restart Uncle Farmer to switch the language.") == "Перезапустите Uncle Farmer."   # loaded for the next windows


@pytest.fixture(scope="module")
def frame() -> Iterator[Any]:
    app = wx.App.Get() or wx.App(False)
    try:
        top = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield top
    top.Destroy()
    del app


def test_a_saved_language_whose_catalog_is_gone_is_kept_by_ok(frame: Any, tmp_path: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.setup import SetupDialog
    monkeypatch.setattr(paths, "LANG", str(tmp_path / "missing"))
    s: dict[str, Any] = {"language": "pt-BR"}
    d = SetupDialog(frame, s)
    try:
        assert d.langs[d.lang.GetSelection()][0] == "pt-BR"
        d.apply()
        assert s["language"] == "pt-BR"
    finally:
        d.Destroy()


def test_the_language_list_still_starts_on_a_known_language(frame: Any) -> None:
    from unclefarmer.gui.setup import SetupDialog
    for saved in ({}, {"language": "en"}, {"language": ""}):
        d = SetupDialog(frame, dict(saved))
        try:
            assert d.langs[d.lang.GetSelection()][0] == "en"
            assert [c for c, _n in d.langs].count("en") == 1
        finally:
            d.Destroy()
