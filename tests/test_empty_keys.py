# pyright: reportPrivateUsage=false
"""The keys the bot always presses are never empty: a saved, imported or typed empty value goes back to the default."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from unclefarmer import paths, settings
from unclefarmer.gui import profile as gui_profile

ALWAYS = settings.ALWAYS_PRESSED_KEYS


def test_the_always_pressed_keys_have_defaults() -> None:
    assert set(ALWAYS) == {"enter_key", "esc_key", "discard_key", "action_menu_key", "teleport_key"}
    for key in ALWAYS:
        assert settings.PROFILE_DEFAULTS[key].strip()


@pytest.mark.parametrize("bad", ["", "   ", None, 5])
def test_upgrade_refills_an_empty_or_odd_key(bad: Any) -> None:
    p = {key: bad for key in ALWAYS}
    p["use_key"] = ""                      # not one of them: left alone
    settings._upgrade_empty_keys(p)
    assert all(p[key] == settings.PROFILE_DEFAULTS[key] for key in ALWAYS)
    assert p["use_key"] == ""


def test_upgrade_keeps_a_key_the_player_chose() -> None:
    p = {"enter_key": "space", "esc_key": "f1"}
    settings._upgrade_empty_keys(p)
    assert p["enter_key"] == "space" and p["esc_key"] == "f1"
    assert p["discard_key"] == settings.PROFILE_DEFAULTS["discard_key"]     # missing: filled


def test_a_saved_profile_with_an_empty_key_loads_with_the_default(tmp_path: Path,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "PROFILES", str(tmp_path / "profiles"))
    settings.save_profile("Hero", dict(settings.PROFILE_DEFAULTS, enter_key="", esc_key="  ", teleport_key="p"))
    got = settings.load_profile("Hero")
    assert got["enter_key"] == settings.PROFILE_DEFAULTS["enter_key"]
    assert got["esc_key"] == settings.PROFILE_DEFAULTS["esc_key"]
    assert got["teleport_key"] == "p"


def test_an_imported_profile_with_an_empty_key_gets_the_default(tmp_path: Path) -> None:
    path = tmp_path / "hero.unclefarmer-profile.json"
    path.write_text(json.dumps({"attack_gap": 0.5, "action_menu_key": "", "discard_key": ""}), encoding="utf-8")
    _name, imported = settings.read_profile_export(str(path))
    assert imported["action_menu_key"] == settings.PROFILE_DEFAULTS["action_menu_key"]
    assert imported["discard_key"] == settings.PROFILE_DEFAULTS["discard_key"]


def _patch(monkeypatch: pytest.MonkeyPatch, said: list[str]) -> None:
    def info(_parent: object, message: str, title: str | None = None) -> None:
        said.append(message)

    def error(_parent: object, _message: str, title: str | None = None) -> None:
        return None

    monkeypatch.setattr(gui_profile, "info", info)
    monkeypatch.setattr(gui_profile, "error", error)


def test_ok_refills_empty_keys_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []
    _patch(monkeypatch, said)
    keys = {k: "x" for k, _label in gui_profile.KEYS}
    for k in ("move.up", "move.down", "move.left", "move.right", "target.west", "target.north", "target.south",
              "target.east", "pk_key", "target_mode_key", "bag_up", "bag_down", "bag_left", "bag_right",
              "use_key", "category_key"):
        keys[k] = "a"
    keys["enter_key"] = ""
    keys["teleport_key"] = "  "
    dlg = SimpleNamespace(keys=keys, attack_keys=SimpleNamespace(GetValue=lambda: ""))   # stops after the keys
    gui_profile.AdvancedDialog.on_ok(dlg, None)  # type: ignore[arg-type]  # pyright: ignore
    assert keys["enter_key"] == settings.PROFILE_DEFAULTS["enter_key"]
    assert keys["teleport_key"] == settings.PROFILE_DEFAULTS["teleport_key"]
    assert len(said) == 1 and "back to their defaults" in said[0]


def test_ok_says_nothing_when_no_key_was_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []
    _patch(monkeypatch, said)
    keys = {k: "a" for k, _label in gui_profile.KEYS}
    dlg = SimpleNamespace(keys=keys, attack_keys=SimpleNamespace(GetValue=lambda: ""))
    gui_profile.AdvancedDialog.on_ok(dlg, None)  # type: ignore[arg-type]  # pyright: ignore
    assert said == []
