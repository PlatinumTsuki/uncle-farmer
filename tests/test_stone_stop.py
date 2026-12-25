# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""A walk stuck for good with the stones box unticked ("Use teleport stones and the hearthstone from the bag in
routes and when stuck"): the run stops with that as its reason, and what follows - the guard that ends the run
somewhere safe, a character chain, a tool - goes on as after any other stop: the run's ending is decided by its
own boxes ("To end on a map without monsters, go home with the hearthstone first", the plan's end), never by the stones box. The reason is said aloud
once, when the bot decides (the walk's side is in test_walking.py), and only written down by the run's end."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from conftest import as_bot, stand_in

from test_carry_on import make_run
from test_end_of_run_decisions import HERO, SparingBot
from test_farming import Farm, labels, zone_stub
from test_runner import FarmingRunner, make
from unclefarmer.engine import chain, runner as R
from unclefarmer.engine.botparts import farming
from unclefarmer.engine.botparts.base import Stopped

KEPT = ('stuck near 12,5; the hearthstone was not used because "Use teleport stones and the hearthstone from the bag '
        'in routes and when stuck" is unticked')


def kept_stop() -> Stopped:
    """What _walk_stuck raises when every way out failed and the hearthstone was kept back (it said so aloud)."""
    stop = Stopped(KEPT)
    stop.told = True
    return stop


class StuckKept(FarmingRunner):
    def run(self) -> None:
        super().run()
        raise kept_stop()


class StuckAsEver(FarmingRunner):
    def run(self) -> None:
        super().run()
        raise Stopped("stuck near 12,5 and every way out failed - stopping")


def plain(logs: list[tuple[str, bool]]) -> list[tuple[str, bool]]:
    """What the run logged, without the time each line starts with."""
    return [(re.sub(r"^\d\d:\d\d:\d\d\s+", "", line), spoken) for line, spoken in logs]


def chain_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
              runner: type[FarmingRunner]) -> tuple[R.Run, list[tuple[str, bool]]]:
    run, _links, logs, _done = make(monkeypatch, tmp_path, runner=runner)
    monkeypatch.setattr(R, "Bot", SparingBot)
    run.in_chain = True
    return run, logs


# ---------------------------------------------------------------- what the player and the chain are told
def test_the_run_ends_with_the_stone_as_its_reason_written_down_and_not_said_twice(monkeypatch: pytest.MonkeyPatch,
                                                                                   tmp_path: Path) -> None:
    run, logs = chain_run(monkeypatch, tmp_path, StuckKept)
    run.run()
    assert run.why == KEPT                                            # the results and the window carry it
    ends = [(line, spoken) for line, spoken in plain(logs) if KEPT in line]
    assert ends == [("stopped: " + KEPT, False)]                      # written down; the bot said it when it decided
    assert run.safety_stop and not run.failed                          # a stop for trouble, as a stuck always was


def test_a_stuck_stop_with_no_stone_involved_is_as_it_always_was(monkeypatch: pytest.MonkeyPatch,
                                                                 tmp_path: Path) -> None:
    run, logs = chain_run(monkeypatch, tmp_path, StuckAsEver)
    run.run()
    why = "stuck near 12,5 and every way out failed - stopping"
    assert run.why == why and run.safety_stop
    assert ("stopped: " + why, True) in plain(logs)                   # nobody said it before: the end does


def test_a_reason_said_when_it_was_decided_is_said_again_if_the_run_ends_on_something_else(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The silence is only for the very sentence that was said: a later reason (an After step that failed) is not."""
    run, _links, logs, _done = make(monkeypatch, tmp_path)
    run.told_why = KEPT
    run._wrap_up({}, KEPT, [])
    run._wrap_up({}, "an After step failed", [])
    run._wrap_up({}, "", [])
    stopped = [(line, spoken) for line, spoken in plain(logs) if line.startswith("stopped:")]
    assert stopped == [("stopped: " + KEPT, False), ("stopped: an After step failed", True), ("stopped: ", True)]


def test_a_run_that_was_told_nothing_says_its_reason(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, _links, logs, _done = make(monkeypatch, tmp_path)
    run._wrap_up({}, KEPT, [])
    run._wrap_up({}, "", [])                       # (told_why is empty: even an empty reason matches nothing)
    assert [spoken for _line, spoken in plain(logs) if _line.startswith("stopped:")] == [True, True]


def test_in_a_character_chain_the_row_is_over_for_the_day_and_the_chain_goes_on(monkeypatch: pytest.MonkeyPatch,
                                                                                tmp_path: Path) -> None:
    run, _logs = chain_run(monkeypatch, tmp_path, StuckKept)
    run.run()
    assert run.ended_by_itself and run.drop_spare is None             # not sent back to the same place
    state = chain.State(999, [chain.Row(HERO, "plan", "Night")], current=chain.Row(HERO, "plan", "Night"))
    assert chain.after_run(state, False, run.ended_by_itself, run.game_lost, run.drop_spare, run.end_kind) == "next"
    assert chain.next_row(state.rows, chain.done_today(), {}) is None


def test_a_tool_or_an_errand_that_gets_stuck_this_way_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, _logs = chain_run(monkeypatch, tmp_path, StuckKept)
    run.kind = "tool"
    run.run()
    assert run.failed and run.why == KEPT


def test_the_player_who_asked_is_told_the_cause_not_the_ordinary_stuck(monkeypatch: pytest.MonkeyPatch,
                                                                       tmp_path: Path) -> None:
    told: list[str] = []
    run, _logs = chain_run(monkeypatch, tmp_path, StuckKept)
    run.tell = told.append                                            # type: ignore[attr-defined]
    run.run()
    assert told == ["Stopped: " + KEPT]


# ---------------------------------------------------------------- the guard that ends the run: the real finish
class Ender(Farm):
    """The farming bot of test_farming, with what Run._stopped and Run.guard ask of a bot."""

    def __init__(self, profile: dict[str, Any] | None = None) -> None:
        super().__init__(profile)
        self.defended = 0

    def defend(self) -> None:
        self.defended += 1

    def check_game(self, force: bool = False) -> None:
        pass


def ending(monkeypatch: pytest.MonkeyPatch, stop: Stopped, end: tuple[str, ...] = ("start",),
           profile: dict[str, Any] | None = None) -> Ender:
    """The run stops on `stop` at a place in monster land, where the start was not read, and its guard ends it."""
    labels(monkeypatch)
    monkeypatch.setattr(farming.beasts, "off", stand_in(farming.beasts.off, lambda b: None))
    zone_stub(monkeypatch)
    run = make_run()
    bot = Ender(profile)          # the stones box unticked (no key), "To end on a map without monsters, go home with the hearthstone first" ticked, a stone in the bag
    bot.end_place = end           # type: ignore[assignment]
    bot.start_place = None
    bot.hearthstone = True
    bot.leave_monsters = lambda: bot.leave_calls.append(True)
    run.bot = as_bot(bot)
    assert run._stopped(stop) == str(stop)
    return bot


@pytest.mark.parametrize("end", [("safe",), ("start",), ("place",), ("hearthstone",)],
                         ids=["safe", "start not read", "place without a map", "named hearthstone"])
def test_the_guard_of_a_run_stopped_this_way_ends_as_the_end_box_says(monkeypatch: pytest.MonkeyPatch,
                                                                     end: tuple[str, ...]) -> None:
    """The stones box decides routes and stuck walks, not the ending: "To end on a map without monsters, go home with the hearthstone first" (ticked
    unless changed) takes the stone for the ending, after this stop as after any other (the plan's own "Home, with
    the hearthstone" end always does)."""
    kept = ending(monkeypatch, kept_stop(), end=end)
    other = ending(monkeypatch, Stopped("couldn't respawn - please do it by hand"), end=end)
    assert kept.defended == 1
    assert kept.go_home_calls == other.go_home_calls == [1]
    assert kept.leave_calls == other.leave_calls == []


@pytest.mark.parametrize("end", [("safe",), ("start",), ("place",)])
def test_with_the_end_box_unticked_such_a_run_walks_to_a_safe_map_and_uses_no_stone(monkeypatch: pytest.MonkeyPatch,
                                                                                    end: tuple[str, ...]) -> None:
    bot = ending(monkeypatch, kept_stop(), end=end, profile={"end_with_hearthstone": False})
    assert bot.go_home_calls == [] and bot.leave_calls == [True]


def test_the_plans_own_hearthstone_end_is_done_with_both_boxes_unticked(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = ending(monkeypatch, kept_stop(), end=("hearthstone",),
                 profile={"end_with_hearthstone": False, "use_travel_items": False})
    assert bot.go_home_calls == [1]


def test_a_run_that_stays_where_it_is_does_not_guard_at_all(monkeypatch: pytest.MonkeyPatch) -> None:
    """Called away by a player (come, home): no guard, no end place, nothing to end."""
    stop = kept_stop()
    stop.stay = True
    bot = ending(monkeypatch, stop)
    assert bot.go_home_calls == [] and bot.leave_calls == [] and bot.defended == 1
