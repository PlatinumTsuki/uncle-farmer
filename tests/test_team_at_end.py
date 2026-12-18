# pyright: reportPrivateUsage=false
"""Which runs end with the Team tab's end gestures (runner.TEAM_AT_END_TOOLS): the ones that farm and the
Dungeons tool; never a walking job, an errand, a trigger list, another tool or a script with no farm."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from conftest import as_bot, stand_in
from test_farming import Farm
from test_team_handover import HandGame, bot
from unclefarmer.engine import runner as R
from unclefarmer.engine import teamlead
from unclefarmer.engine.botparts import farming
from unclefarmer.engine.script import parse


def run_of(kind: str, text: str, walk: bool = False) -> tuple[Any, Any]:
    run = R.Run(text, "Title", 1, lambda line, speak, run: None, lambda reason, run: None, walk=walk)
    run.kind = kind
    main, subs, _on_stop = parse(text)
    return run, SimpleNamespace(main=main, subs=subs)


@pytest.mark.parametrize("kind, text, walk, expected", [
    ("plan", "farm map=5281 minutes=5\n", False, True),
    ("script", "farm map=5281 minutes=5\n", False, True),
    ("script", "wait 1\n", False, False),              # a script with no farm line
    ("plan", "farm map=5281 minutes=5\n", True, False),    # the walking assistant
    ("tool", "dungeon", False, True),                  # Dungeons
    ("tool", "dungeon\n", False, True),
    ("tool", "gem_maker\n", False, False),             # any other tool
    ("errand", "chores\n", False, False),
    ("trigger", "after", False, False),
])
def test_which_runs_end_with_the_team_gestures(kind: str, text: str, walk: bool, expected: bool) -> None:
    if kind == "trigger":
        run, _script = run_of("script", "wait 1\n")
        run.kind = "trigger"
        script = SimpleNamespace(main=[], subs={})
    else:
        run, script = run_of(kind, text if kind != "tool" or text.startswith("dungeon") else "wait 1\n", walk)
        run.text = text
    assert run._team_at_end(script) is expected


def test_the_end_of_a_run_leaves_the_team_alone_unless_the_run_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[bool] = []
    monkeypatch.setattr(farming.teamlead, "at_end", stand_in(teamlead.at_end, lambda b: calls.append(True)))
    monkeypatch.setattr(farming.beasts, "off", stand_in(farming.beasts.off, lambda b: None))
    b = Farm()
    b.end_place = ("here",)
    b.finish()                                 # a bot no run marked: nothing, as for a walking job
    assert calls == []
    b.team_at_end = True
    b.finish()
    assert calls == [True]


def test_a_team_already_handed_over_is_not_handed_twice() -> None:
    game = HandGame({"Bob": (555, True)})
    b = bot(game, ["Bob"])
    teamlead.at_end(as_bot(b))
    assert game.leader is False
    opened = list(game.opened)
    teamlead.at_end(as_bot(b))                 # the end ran again (a guard after a death): nothing more
    assert game.opened == opened


def test_no_team_to_lead_hands_nothing_over_and_says_so() -> None:
    game = HandGame({"Bob": (555, True)}, leader=False)
    b = bot(game, ["Bob"])
    teamlead.at_end(as_bot(b))
    assert "Transfer team leader" not in game.opened
