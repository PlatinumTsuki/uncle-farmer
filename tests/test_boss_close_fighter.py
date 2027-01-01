# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
""""Keep my distance while fighting a boss" ticked on a character that fights from close by: said once
at the start of a run that fights (engine/bossrange tell_close_fighter, engine/runner)."""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import Clock, as_bot, returning, stand_in
from test_classplay import book

from unclefarmer.engine import bossrange, runner, script
from unclefarmer.engine.script import parse

LINE = '"Keep my distance while fighting a boss" changes nothing for this character: it fights from close by'


def heard_as(heard: list[object]) -> Any:
    """In tell_close_fighter's place: the bot of each call, into heard."""
    return stand_in(bossrange.tell_close_fighter, lambda bot, healing=False: heard.append(bot))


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
    monkeypatch.setattr(bossrange, "tell_close_fighter", heard_as(heard))
    main, subs, _on_stop = parse(text)
    lines: Any = SimpleNamespace(main=main, subs=subs)
    bot: Any = SimpleNamespace(p={"boss_fight_keep": True}, check_only=False)
    host: Any = SimpleNamespace(walk=False)
    runner.Run._tell_close_fighter(host, bot, lines)
    assert bool(heard) is said


def test_a_walk_a_check_or_the_box_unticked_says_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    main, subs, _on_stop = parse("farm")
    lines: Any = SimpleNamespace(main=main, subs=subs)
    heard: list[object] = []
    monkeypatch.setattr(bossrange, "tell_close_fighter", heard_as(heard))
    for walk, check, ticked in ((True, False, True), (False, True, True), (False, False, False)):
        bot: Any = SimpleNamespace(p={"boss_fight_keep": ticked}, check_only=check)
        host: Any = SimpleNamespace(walk=walk)
        runner.Run._tell_close_fighter(host, bot, lines)
    assert heard == []


@pytest.mark.parametrize("skills, said", [
    (["Bash"], True),                  # a melee class: nothing to keep, healing or not
    (["Heal"], False),                 # a healer with no attack on its keys keeps it all the same
    (["Fireball"], False),
])
def test_a_follower_that_only_heals_is_told_only_for_a_melee_class(skills: list[str], said: bool) -> None:
    _g, b, _sb = book(Clock(), skills, {"boss_fight_keep": True})
    b.skillbook = None                                        # type: ignore[attr-defined]
    b.lines.clear()
    bossrange.tell_close_fighter(as_bot(b), healing=True)
    assert b.lines == ([LINE] if said else [])


@pytest.mark.parametrize("text, role, healing", [
    ("follow Bob", "heal", True),
    ("follow Bob", "both", False),
    ("follow Bob role=heal", "both", True),
    ("follow Bob role=attack", "heal", False),
    ("follow Bob role=heal\nfollow Bob", "both", False),
    ("repeat 2\n  follow Bob role=heal\nend", "both", True),
    ("farm\nfollow Bob role=heal", "heal", False),
])
def test_a_run_that_only_follows_to_heal_says_so(monkeypatch: pytest.MonkeyPatch, text: str, role: str,
                                                 healing: bool) -> None:
    told_as: list[bool] = []
    monkeypatch.setattr(bossrange, "tell_close_fighter",
                        stand_in(bossrange.tell_close_fighter, lambda bot, healing=False: told_as.append(healing)))
    main, subs, _on_stop = parse(text)
    lines: Any = SimpleNamespace(main=main, subs=subs)
    bot: Any = SimpleNamespace(p={"boss_fight_keep": True, "follow_role": role}, check_only=False)
    host: Any = SimpleNamespace(walk=False)
    runner.Run._tell_close_fighter(host, bot, lines)
    assert told_as == [healing]


def test_a_run_s_start_says_it(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[object] = []
    monkeypatch.setattr(bossrange, "tell_close_fighter", heard_as(heard))
    monkeypatch.setattr(script.Runner, "run", stand_in(script.Runner.run, lambda self: None))
    run = runner.Run('farm', "Caves", os.getpid(), lambda line, speak, run: None, lambda reason, run: None)
    run.kind = "errand"                                       # (no start of its own before the lines)
    bot: Any = SimpleNamespace(p={"boss_fight_keep": True}, check_only=False, finish=lambda: None)
    monkeypatch.setattr(run, "_out_of_danger_at_start", returning(None))
    monkeypatch.setattr(run, "_team_at_end", returning(False))
    run.bot = bot
    assert run._play(bot) is None
    assert heard == [bot]
