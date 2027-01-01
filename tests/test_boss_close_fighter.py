# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
""""Keep my distance while fighting a boss" ticked on a character that fights from close by: said once
at the start of a run that fights (engine/bossrange tell_close_fighter, engine/runner)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from conftest import Clock, as_bot
from test_classplay import book

from unclefarmer.engine import bossrange, runner
from unclefarmer.engine.script import parse

LINE = '"Keep my distance while fighting a boss" changes nothing for this character: it fights from close by'


def told(skills: list[str], **prof: Any) -> list[str]:
    """What a character with these skills on its keys is told at a run's start."""
    _g, b, _sb = book(Clock(), skills, dict({"boss_fight_keep": True}, **prof))
    b.skillbook = None                                        # type: ignore[attr-defined]
    b.lines.clear()
    bossrange.tell_close_fighter(as_bot(b))
    assert b.skillbook is None                                # type: ignore[attr-defined]  (read quietly, not kept)
    return b.lines


@pytest.mark.parametrize("skills, prof", [
    (["Bash", "Formless"], {}),                               # a Warrior
    (["Blade Strike", "Shadow Steps"], {}),                   # an Assassin
    (["Arcane Shot", "Escape"], {"attack_range": 4.5}),       # a Hunter set to fight close
    (["Bash"], {"smart_skills": False}),                      # no skills read: the bot walks up
])
def test_a_close_fighter_is_told(skills: list[str], prof: dict[str, Any]) -> None:
    assert told(skills, **prof) == [LINE]


@pytest.mark.parametrize("skills, prof", [
    (["Arcane Shot", "Escape"], {}),
    (["Fireball"], {"attack_range": 12}),
    (["Bash"], {"boss_fight_keep": False}),
    ([], {}),                                                 # nothing on the keys: we can't tell
])
def test_the_others_are_not(skills: list[str], prof: dict[str, Any]) -> None:
    assert told(skills, **prof) == []


@pytest.mark.parametrize("text, said", [
    ("farm minutes=5", True),
    ("dungeon", True),
    ("follow Bob", True),
    ("if hp < 50\n  farm\nend", True),
    ("restock", False),
    ("wait 5", False),
])
def test_only_a_run_that_fights_says_it(monkeypatch: pytest.MonkeyPatch, text: str, said: bool) -> None:
    heard: list[object] = []
    monkeypatch.setattr(bossrange, "tell_close_fighter", heard.append)
    main, subs, _on_stop = parse(text)
    script: Any = SimpleNamespace(main=main, subs=subs)
    bot: Any = SimpleNamespace(p={"boss_fight_keep": True}, check_only=False)
    host: Any = SimpleNamespace(walk=False)
    runner.Run._tell_close_fighter(host, bot, script)
    assert bool(heard) is said


def test_a_walk_a_check_or_the_box_unticked_says_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    main, subs, _on_stop = parse("farm")
    script: Any = SimpleNamespace(main=main, subs=subs)
    heard: list[object] = []
    monkeypatch.setattr(bossrange, "tell_close_fighter", heard.append)
    for walk, check, ticked in ((True, False, True), (False, True, True), (False, False, False)):
        bot: Any = SimpleNamespace(p={"boss_fight_keep": ticked}, check_only=check)
        host: Any = SimpleNamespace(walk=walk)
        runner.Run._tell_close_fighter(host, bot, script)
    assert heard == []
