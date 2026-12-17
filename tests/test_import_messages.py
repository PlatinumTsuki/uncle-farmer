"""Every way a plan or a character-settings file can be refused is told through _(): with a catalog that
marks each text, no refusal reaches the player in English only."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import catalog, i18n, paths, settings
from unclefarmer.engine import plan

MARK = "<<"
PLAN_ERRORS: list[Any] = [
    "[1]",
    {"language": "en"},
    {"format": "other"},
    {"format": plan.PLAN_EXPORT_FORMAT, "version": 99, "plan": {}},
    {"format": plan.PLAN_EXPORT_FORMAT, "version": plan.PLAN_EXPORT_VERSION},
    {"name": "A", "spots": 5},
    {"name": "A", "spots": 5, "stop_at_clock": [1]},
    {"name": "  "},
    {"name": "A\nB"},
    {"name": "A", "stop_at_clock": "soon"},
    {"name": "A", "spots": [dict(plan.new_step(5281), patrol="zigzag")]},
    {"name": "A", "rotation": "round", "spots": [dict(plan.new_step(5361), minutes=0, kills=0, drop_minutes=0),
                                                  dict(plan.new_step(5281), minutes=0, drop_minutes=120)]},
]
PROFILE_ERRORS: list[Any] = [
    "[1]",
    {"language": "en"},
    {"format": "other"},
    {"format": settings.PROFILE_EXPORT_FORMAT, "version": 99},
    {"format": settings.PROFILE_EXPORT_FORMAT, "version": settings.PROFILE_EXPORT_VERSION, "character": " ",
     "settings": {}},
    {"format": settings.PROFILE_EXPORT_FORMAT, "version": settings.PROFILE_EXPORT_VERSION, "character": "Hero",
     "settings": 5},
    {"format": settings.PROFILE_EXPORT_FORMAT, "version": settings.PROFILE_EXPORT_VERSION, "character": "Hero",
     "settings": {"attack_gap": "wide"}},
    {"format": settings.PROFILE_EXPORT_FORMAT, "version": settings.PROFILE_EXPORT_VERSION, "character": "Hero",
     "settings": {"attack_gap": "wide", "pk_mode": "often"}},
]


@pytest.fixture(scope="module")
def marked_lang(tmp_path_factory: pytest.TempPathFactory) -> str:
    """A catalog folder where every text of the program starts with MARK."""
    package = os.path.dirname(os.path.abspath(catalog.__file__))
    lang = str(tmp_path_factory.mktemp("marked") / "lang")
    catalog.compile_catalog(lang, "zz", {"language": "zz"}, [(s, MARK + s) for s in catalog.extract(package)])
    return lang


@pytest.fixture(autouse=True)
def marked_catalog(marked_lang: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(paths, "LANG", marked_lang)
    i18n.load("zz")
    yield
    i18n.load("en")


def refusal(read: Any, content: Any, tmp_path: Path) -> str:
    source = tmp_path / "x.json"
    source.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    with pytest.raises(ValueError) as caught:
        read(str(source))
    return str(caught.value)


@pytest.mark.parametrize("content", PLAN_ERRORS, ids=lambda c: str(c)[:40])
def test_every_plan_refusal_is_translated(content: Any, tmp_path: Path) -> None:
    assert refusal(plan.read_import, content, tmp_path).startswith(MARK)


@pytest.mark.parametrize("content", PROFILE_ERRORS, ids=lambda c: str(c)[:40])
def test_every_character_settings_refusal_is_translated(content: Any, tmp_path: Path) -> None:
    assert refusal(settings.read_profile_export, content, tmp_path).startswith(MARK)


def test_a_file_that_cannot_be_read_is_translated_and_names_the_problem(tmp_path: Path) -> None:
    for read in (plan.read_import, settings.read_profile_export):
        with pytest.raises(ValueError) as caught:
            read(str(tmp_path / "missing.json"))
        assert str(caught.value).startswith(MARK + "couldn't read the file: ")
        assert "missing.json" in str(caught.value)
        assert refusal(read, "{not json", tmp_path).startswith(MARK + "couldn't read the file: ")


def test_a_translation_with_a_mistyped_name_falls_back_to_the_english_refusal(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lang = str(tmp_path / "lang")
    catalog.compile_catalog(lang, "yy", {"language": "yy"}, [("the plan has an invalid field: {fields}", "bad: {fieldz}")])
    monkeypatch.setattr(paths, "LANG", lang)
    i18n.load("yy")
    assert refusal(plan.read_import, {"name": "A", "spots": 5}, tmp_path) == "the plan has an invalid field: spots"
