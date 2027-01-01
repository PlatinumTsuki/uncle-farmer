"""A flee skill the class should use while walking off from a boss (engine/bossflight) on no skill
key: said once a run (combat.tell_missing).

The skills go through a real SkillBook and the pretend game (test_classplay)."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, as_parts
from test_classplay import book

from unclefarmer.engine.combat import SkillBook

HEAD = "learned but on no skill key, so not used when walking off from a boss: "


def said(b: Any) -> list[str]:
    return [line[len(HEAD):].split(" - ")[0] for line in b.lines if line.startswith(HEAD)]


@pytest.mark.parametrize("keys, learned, skill", [
    (["Fireball"], ["Invisibility"], "Invisibility"),
    (["Arcane Shot"], ["Escape"], "Escape"),
    (["Retribution"], ["Divine Protection"], "Divine Protection"),
    (["Blade Strike"], ["Shadow Steps"], "Shadow Steps"),
])
def test_a_flee_skill_on_no_key_is_named(keys: list[str], learned: list[str], skill: str) -> None:
    _g, b, _sb = book(Clock(), keys, learned=learned)
    assert said(b) == [skill]


def test_once_a_run_however_often_the_keys_are_read() -> None:
    clock = Clock()
    _g, b, sb = book(clock, ["Fireball"], learned=["Invisibility"])
    sb.reread()
    SkillBook(as_parts(b))                                   # a book read anew (keys placed, say)
    assert said(b) == ["Invisibility"]


@pytest.mark.parametrize("keys, learned, prof", [
    (["Fireball", "Invisibility"], [], {}),                                   # on a key
    (["Fireball"], ["Invisibility"], {"skill_use": {"Invisibility": "never"}}),
    (["Fireball"], ["Invisibility"], {"boss_distance": 0}),                   # never walks off
    (["Fireball"], ["Invisibility"], {"smart_skills": False}),                # picks no skills
    (["Fireball"], [], {}),                                                   # not learned
    (["Bash"], ["Formless"], {}),                                             # a class that raises nothing
])
def test_nothing_to_say(keys: list[str], learned: list[str], prof: dict[str, Any]) -> None:
    _g, b, _sb = book(Clock(), keys, profile=prof, learned=learned)
    assert said(b) == []


def test_a_shield_is_named_by_the_usual_line_only() -> None:
    _g, b, _sb = book(Clock(), ["Fireball"], learned=["Magic Shield", "Invisibility"])
    assert said(b) == ["Invisibility"]
    assert any(line.startswith("learned but on no skill key, so never used: Magic Shield") for line in b.lines)


def test_a_quiet_reading_says_nothing_and_leaves_it_to_the_run() -> None:
    clock = Clock()
    _g, b, _sb = book(clock, ["Fireball", "Invisibility"])      # (on a key: nothing told yet)
    b.lines.clear()
    b.a.skills = ["Fireball"]                                    # type: ignore[attr-defined]
    b.a.learned = ["Invisibility"]                               # type: ignore[attr-defined]
    SkillBook(as_parts(b), quiet=True)
    assert said(b) == []
    SkillBook(as_parts(b))
    assert said(b) == ["Invisibility"]
