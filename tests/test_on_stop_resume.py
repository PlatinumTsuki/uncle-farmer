"""A run cut off while its script's on_stop block runs (engine/script.py, engine/resume.py): the place kept
says that the script's own lines are over, so carrying on runs what is left of on_stop and ends the way the
script ended, and never runs the script's own lines again. The script Runner alone, with a bot that records
what it is asked (no game): the run's own end is in test_on_stop_run.py."""

from __future__ import annotations

import copy
from typing import Any, cast

import pytest

from conftest import as_bot
from test_script import FakeBot
from unclefarmer.engine import resume, script as S
from unclefarmer.engine.botparts.base import DayOver, GameBroken, GameLost, Stopped, WrongCharacter
from unclefarmer.link import AgentError

BODY = "say m0\nsay m1\nsay m2\n"
ON_STOP = "on_stop\n  say s0\n  say s1\n  say s2\nend\n"
TEXT = ON_STOP + BODY


class CutBot(FakeBot):
    """A bot whose chosen `say` line raises as it is said (the game going away in the middle of the line),
    after noting where the script was then (what the next 20-second save would have kept)."""

    def __init__(self, cuts: dict[str, Any] | None = None, **kw: Any) -> None:
        super().__init__(**kw)
        self.cuts = dict(cuts or {})            # the text said -> an exception, or (lines to let pass first, an exception)
        self.said: list[str] = []
        self.runner: S.Runner | None = None
        self.at_cut: dict[str, Any] | None = None
        self.farmed = False
        self.daily_done = False
        self.checks = 0
        self.check_raises: list[BaseException] = []

    def log(self, line: str, speak: bool = False) -> None:
        super().log(line, speak)
        if not speak:
            return
        self.said.append(line)
        cut: Any = self.cuts.get(line)
        if cut is None:
            return
        let_pass: int = cast("tuple[int, Any]", cut)[0] if isinstance(cut, tuple) else 0
        error: Any = cast("tuple[int, Any]", cut)[1] if isinstance(cut, tuple) else cut
        if let_pass:
            self.cuts[line] = (let_pass - 1, error)
            return
        del self.cuts[line]
        runner = self.current()
        self.at_cut = copy.deepcopy(runner.position()) if runner is not None else None
        if isinstance(error, BaseException):
            raise error
        error()                                 # (something to do, such as pressing Stop; it may raise)

    def current(self) -> S.Runner | None:
        """The script Runner this bot is working for."""
        return self.runner

    def check(self) -> None:
        self.checks += 1
        if self.check_raises:
            raise self.check_raises.pop(0)
        if self.stop_event.is_set():
            raise Stopped("stopped by you", final=True)


class Played:
    def __init__(self, bot: CutBot, runner: S.Runner, places: list[dict[str, Any] | None], error: BaseException | None):
        self.bot, self.runner, self.places, self.error = bot, runner, places, error

    @property
    def said(self) -> list[str]:
        return self.bot.said

    @property
    def row(self) -> dict[str, Any]:
        """The place the last of the run's own saves kept (what the file holds)."""
        kept = [p for p in self.places if p is not None]
        assert kept, "no place was kept"
        return kept[-1]


def play(text: str, cuts: dict[str, Any] | None = None, row: dict[str, Any] | None = None,
         bot: CutBot | None = None, **kw: Any) -> Played:
    """Run the script (from a saved row, when given) until it ends or is cut; every place the run asks to be
    kept is noted, as Run.save_place would be asked."""
    bot = bot or CutBot(cuts, **kw)
    runner = S.Runner(as_bot(bot), text)
    bot.runner = runner
    places: list[dict[str, Any] | None] = []
    runner.on_place = lambda: places.append(copy.deepcopy(runner.position()))
    if row is not None:
        runner.resume_from(row)
    error: BaseException | None = None
    try:
        runner.run()
    except BaseException as e:      # noqa: BLE001 - the test looks at what ended it
        error = e
    return Played(bot, runner, places, error)


# ---------------------------------------------------------------- the place says it is in on_stop
def test_a_place_saved_inside_on_stop_says_so() -> None:
    got = play(TEXT, {"s1": GameLost("gone")})
    row = got.row
    assert row["path"] == [{"i": 3}]            # an older version: the script's own lines are all done
    cause = row[resume.ON_STOP]
    assert cause["why"] == "end" and cause["farmed"] is False and cause["upto"] == 3
    assert cause["path"] == [{"i": 1}]          # on_stop's own line
    assert resume.on_stop_cause(row) is not None


def test_nothing_says_so_while_the_scripts_own_lines_run() -> None:
    got = play(TEXT, {"m1": GameLost("gone")})
    assert isinstance(got.error, GameLost)
    assert got.places == [] and got.runner.position() is None
    assert got.said == ["m0", "m1"]                     # no on_stop: the game is gone
    assert resume.ON_STOP not in (got.bot.at_cut or {})
    assert got.bot.at_cut is not None and got.bot.at_cut["path"] == [{"i": 1}]


def test_a_script_with_no_on_stop_says_only_that_its_lines_are_over() -> None:
    got = play(BODY)
    assert got.error is None
    assert len(got.places) == 1                         # the way to the end place that follows is kept as done
    cause = got.row[resume.ON_STOP]
    assert cause["why"] == "end" and cause["path"] == [{"i": 0}] and got.row["path"] == [{"i": 3}]


def test_a_runner_that_never_ran_has_no_place() -> None:
    assert S.Runner(as_bot(FakeBot()), TEXT).position() is None


def test_a_place_read_as_the_lines_end_is_not_marked_as_one_in_on_stop() -> None:
    """The thread that keeps the place now and then reads it while the script's own thread goes on: a row
    built from the lines' frames never carries the cause of the lines' end, whose path would be theirs."""
    bot = CutBot()
    runner = S.Runner(as_bot(bot), TEXT)
    bot.runner = runner
    runner.trail.append({"i": 2})

    def minutes() -> float:             # the script's own lines end while the row is being built
        runner.ending = {"why": "end", "farmed": False, "upto": 3}
        return 0.0
    bot.minutes = minutes               # type: ignore[method-assign]
    row = runner.position()
    assert row is not None and resume.ON_STOP not in row and row["path"] == [{"i": 2}]
    assert resume.on_stop_cause(row) is None
    again = runner.position()           # the next one is read with the lines over: marked
    assert again is not None and resume.on_stop_cause(again) is not None and again["path"] == [{"i": 3}]


def test_the_phase_only_moves_forward() -> None:
    bot = CutBot()
    runner = S.Runner(as_bot(bot), TEXT)
    assert runner.phase() == (False, False)
    runner.ending = {"why": "end"}
    assert runner.phase() == (True, False)
    runner.ending_done = True
    assert runner.phase() == (True, True)


def test_on_stop_has_begun_once_its_first_line_got_past_its_check() -> None:
    """What the run's end reads to tell a game found lost as on_stop began (the Stop that came before was a
    symptom of it) from one lost in on_stop's own work."""
    bot = CutBot()

    def stop() -> None:
        bot.check_raises = [GameLost("gone")]          # found at on_stop's very first check
        raise Stopped("walk stuck")
    bot.cuts["m1"] = stop
    first = play(TEXT, bot=bot)
    assert isinstance(first.error, GameLost) and first.said == ["m0", "m1"] and not first.runner.ending_begun
    in_the_line = play(TEXT, {"m1": Stopped("walk stuck"), "s0": GameLost("gone")})
    assert isinstance(in_the_line.error, GameLost) and in_the_line.runner.ending_begun      # lost in the line itself
    assert play(TEXT).runner.ending_begun
    assert not play(TEXT, {"m1": GameLost("gone")}).runner.ending_begun                      # lost in the script: no on_stop
    assert not play(BODY).runner.ending_begun                                               # no on_stop at all


# ---------------------------------------------------------------- carrying on inside on_stop
def test_carried_on_inside_on_stop_runs_the_rest_of_it_and_none_of_the_script() -> None:
    first = play(TEXT, {"s1": GameLost("gone")})
    assert first.said == ["m0", "m1", "m2", "s0", "s1"]
    again = play(TEXT, row=first.row)
    assert again.error is None
    assert again.said == ["s1", "s2"]                   # the line under way starts again; s0 is done; no m
    assert again.runner.carrying_ending


def test_the_lines_before_the_line_under_way_do_not_come_back() -> None:
    first = play(TEXT, {"s2": AgentError("no_game")})
    assert play(TEXT, row=first.row).said == ["s2"]


def test_the_place_is_kept_as_each_line_of_on_stop_begins_and_when_it_is_done() -> None:
    text = ("sub tidy\n  say t0\n  say t1\nend\n"
            "on_stop\n  say s0\n  repeat 3\n    say r\n  end\n  call tidy\n  say s3\nend\nsay m0\n")
    got = play(text)
    assert got.error is None
    # four lines of on_stop (the loop is one), and "on_stop done": never one per turn of a loop or line of a sub
    paths = [p[resume.ON_STOP]["path"] for p in got.places if p]
    assert paths == [[{"i": 0}], [{"i": 1}], [{"i": 2}], [{"i": 3}], [{"i": 4}]]
    assert got.said.count("r") == 3 and got.said.count("t1") == 1


def test_a_cut_after_on_stop_ended_runs_none_of_it_again() -> None:
    done = play(TEXT)
    assert done.error is None and done.said == ["m0", "m1", "m2", "s0", "s1", "s2"]
    row = done.runner.position()
    assert row is not None and row[resume.ON_STOP]["path"] == [{"i": 3}]
    again = play(TEXT, row=row)
    assert again.error is None and again.said == []
    assert not [line for line, _speak in again.bot.logs if line == "running on_stop"]     # nothing of it is run
    assert again.bot.watches == []


def test_the_stop_command_ends_the_script_like_a_normal_end() -> None:
    text = ON_STOP + "say m0\nstop all done\nsay m1\n"
    first = play(text, {"s0": GameLost("gone")})
    assert first.said == ["m0", "s0"]
    assert first.row[resume.ON_STOP]["why"] == "end" and first.row[resume.ON_STOP]["upto"] == 1
    again = play(text, row=first.row)
    assert again.error is None and again.said == ["s0", "s1", "s2"]


def test_the_progress_of_a_farm_in_on_stop_is_kept_and_carried_on() -> None:
    text = "on_stop\n  say s0\n  farm map=5121 minutes=30\n  say s2\nend\nsay m0\n"
    bot = CutBot(kills=0)
    runner = S.Runner(as_bot(bot), text)
    bot.runner = runner
    seen: list[dict[str, Any] | None] = []

    def farm(mid: int, **kw: Any) -> None:
        bot.kills += 4                      # the farm kills four, and the next tick of the run's place comes
        seen.append(copy.deepcopy(runner.position()))
        raise AgentError("no_game")
    bot.farm = farm      # type: ignore[method-assign]
    with pytest.raises(AgentError):
        runner.run()
    cut = seen[0]
    assert cut is not None
    frame = cut[resume.ON_STOP]["path"][0]
    assert frame["i"] == 1 and frame["farm_kills"] == 4
    frame["farm_minutes"] = 12.0
    again = play(text, row=cut, kills=0)
    farms = [c for c in again.bot.calls if c[0] == "farm"]
    assert len(farms) == 1 and farms[0][2]["minutes"] == pytest.approx(18.0)     # 30 less the 12 already farmed
    assert again.said == ["s2"] and again.error is None


def test_the_line_carried_on_into_does_not_overwrite_its_progress_when_it_begins() -> None:
    """A second cut moments after a resume must not lose the minutes of a farm: the line carried on into
    keeps the place it was saved with until the next tick, which has its progress."""
    text = "on_stop\n  say s0\n  farm map=5121 minutes=30\n  say s2\nend\nsay m0\n"
    row = {"path": [{"i": 1}], "vars": {}, "minutes": 5.0, "kills": 0,
           resume.ON_STOP: {"why": "end", "farmed": True, "upto": 1,
                            "path": [{"i": 1, "farm_minutes": 12.0, "farm_kills": 3}]}}
    got = play(text, row=row)
    assert got.error is None
    farms = [c for c in got.bot.calls if c[0] == "farm"]
    assert farms[0][2]["minutes"] == pytest.approx(18.0)
    # the places asked for: the line after the farm, and "done" - none for the farm line carried on into
    paths = [p[resume.ON_STOP]["path"] for p in got.places if p]
    assert paths == [[{"i": 2}], [{"i": 3}]]


# ---------------------------------------------------------------- how the script's own lines ended
@pytest.mark.parametrize("flags", [{}, {"final": True}, {"stay": True}, {"asked": True}, {"plan_rule": True},
                                   {"chain_end": "done"}, {"final": True, "plan_rule": True, "chain_end": "day_over"}])
def test_a_stop_that_ended_the_script_is_raised_again_after_on_stop(flags: dict[str, Any]) -> None:
    stop = Stopped("the stop rule fired", final=flags.get("final", False))
    for name in ("stay", "asked", "plan_rule", "chain_end"):
        if name in flags:
            setattr(stop, name, flags[name])
    first = play(TEXT, {"m1": stop, "s1": GameLost("gone")})
    assert first.said == ["m0", "m1", "s0", "s1"]
    cause = first.row[resume.ON_STOP]
    assert cause["why"] == "stopped" and cause["message"] == "the stop rule fired"
    assert cause["upto"] == 1
    again = play(TEXT, row=first.row)
    assert again.said == ["s1", "s2"]                   # the rest of on_stop, no script line
    assert isinstance(again.error, Stopped) and str(again.error) == "the stop rule fired"
    assert again.error.final is flags.get("final", False)
    for name in ("stay", "asked", "plan_rule"):
        assert getattr(again.error, name, False) is flags.get(name, False)
    assert getattr(again.error, "chain_end", "") == flags.get("chain_end", "")


def test_the_place_says_whether_the_run_had_farmed() -> None:
    never = play(TEXT, {"m0": Stopped("not yet"), "s0": GameLost("gone")})
    assert never.row[resume.ON_STOP]["farmed"] is False        # stopped before its first farm: no After list later
    bot = CutBot()
    bot.farmed = True
    farmed = play(TEXT, {"s0": GameLost("gone")}, bot=bot)
    assert farmed.row[resume.ON_STOP]["farmed"] is True


def test_on_stop_after_the_end_of_the_script_ends_it_normally_not_as_a_stop() -> None:
    first = play(TEXT, {"s1": GameLost("gone")})
    again = play(TEXT, row=first.row)
    assert again.error is None                          # no Stopped to raise: the script had ended by itself


def test_lines_that_set_how_the_run_ends_are_read_again_up_to_where_the_script_ended() -> None:
    text = ("on_stop\n  say s0\n  say s1\nend\n"
            "end_at here\nkeep_drop 30\nsay m0\nstop_when kills >= 5 : enough\nsay m1\nkeep_level 4000\nsay m2\n")
    stop = Stopped("walked into a wall")
    first = play(text, {"m1": stop, "s1": GameLost("gone")})
    assert first.row[resume.ON_STOP]["upto"] == 4
    again = play(text, row=first.row)
    assert again.error is not None
    bot = again.bot
    assert bot.end_place == ("here",) and getattr(bot, "drop_keep", None) == 30       # read again, as for any run carried on
    assert not hasattr(bot, "level_keep")                                              # that line was never reached
    assert bot.watches == []                                                           # (on_stop clears the watches)
    assert again.said == ["s1"]


def test_a_stop_rule_read_again_does_not_fire_inside_the_cleaning_up() -> None:
    text = "on_stop\n  say s0\n  say s1\nend\nstop_when kills >= 0 : always\nsay m0\n"
    first = play(text, {"s0": GameLost("gone")})
    again = play(text, row=first.row)
    assert again.said == ["s0", "s1"] and again.error is None
    assert again.bot.watches == []                      # (on_stop clears the watches, as it does after the script)


# ---------------------------------------------------------------- what is left of on_stop is a whole script's blocks
def test_a_sub_called_from_on_stop_is_carried_on_inside_the_sub() -> None:
    text = "sub tidy\n  say t0\n  say t1\n  say t2\nend\non_stop\n  say s0\n  call tidy\n  say s2\nend\nsay m0\n"
    first = play(text, {"t1": GameLost("gone")})
    assert first.bot.at_cut is not None
    cut = first.bot.at_cut[resume.ON_STOP]["path"]
    assert cut == [{"i": 1}, {"i": 1}]                  # on_stop's call line, the sub's second line
    again = play(text, row=first.bot.at_cut)
    assert again.said == ["t1", "t2", "s2"]


def test_a_loop_of_on_stop_keeps_its_turn() -> None:
    text = "on_stop\n  repeat 3\n    say r\n  end\n  say tail\nend\nsay m0\n"
    first = play(text, {"r": (1, GameLost("gone"))})
    assert first.bot.at_cut is not None and first.bot.at_cut[resume.ON_STOP]["path"][0]["turn"] == 2
    again = play(text, row=first.bot.at_cut)
    assert again.said == ["r", "r", "tail"]             # turn 2 again, then turn 3


def test_an_if_of_on_stop_keeps_its_branch() -> None:
    text = "on_stop\n  if kills >= 5\n    say big\n  else\n    say small\n    say more\n  end\n  say tail\nend\nsay m0\n"
    first = play(text, {"small": GameLost("gone")}, kills=0)
    assert first.bot.at_cut is not None
    again = play(text, row=first.bot.at_cut, kills=900)          # the condition would say otherwise now
    assert again.said == ["small", "more", "tail"]


def test_the_values_the_script_set_come_back_for_on_stop() -> None:
    text = "on_stop\n  say n is {n}, kills {kills}\nend\nset n = 5\nsay m0\n"
    first = play(text, {"n is 5, kills 7": GameLost("gone")}, kills=7)
    again = play(text, row=first.row, kills=0)
    assert again.said == ["n is 5, kills 7"]


def test_two_cuts_in_a_row_keep_the_marker_and_the_progress() -> None:
    first = play(TEXT, {"s1": GameLost("gone")})
    second = play(TEXT, {"s2": GameLost("again")}, row=first.row)
    assert second.said == ["s1", "s2"]
    cause = second.row[resume.ON_STOP]
    assert cause["why"] == "end" and cause["upto"] == 3 and cause["path"] == [{"i": 2}]
    third = play(TEXT, row=second.row)
    assert third.error is None and third.said == ["s2"]


# ---------------------------------------------------------------- the rows an older version wrote
def test_a_row_of_an_older_version_is_carried_on_as_before() -> None:
    old: dict[str, Any] = {"path": [{"i": 1}], "vars": {}, "minutes": 3.0, "kills": 0}
    got = play(TEXT, row=old)
    assert not got.runner.carrying_ending
    assert got.said == ["m1", "m2", "s0", "s1", "s2"]   # the script from the line, then on_stop from its start


@pytest.mark.parametrize("bad", [True, "yes", 5, [], None, 1.5])
def test_a_key_that_is_not_an_object_is_read_as_an_older_row(bad: Any) -> None:
    got = play(TEXT, row={"path": [{"i": 2}], resume.ON_STOP: bad})
    assert not got.runner.carrying_ending
    assert got.said == ["m2", "s0", "s1", "s2"]


@pytest.mark.parametrize(("marker", "ends"), [
    ({}, False),
    ({"why": 5}, False),
    ({"why": "end", "farmed": "yes", "upto": "x", "path": "oops"}, False),
    ({"why": "stopped"}, True),
    ({"why": "stopped", "message": 7, "final": "yes", "stay": 1, "asked": [], "chain_end": 3}, True),
    ({"why": "stopped", "message": "x" * 900, "plan_rule": True}, True),
])
def test_a_marker_that_is_badly_written_never_ends_the_run_with_an_error_of_its_own(marker: dict[str, Any],
                                                                                  ends: bool) -> None:
    got = play(TEXT, row={"path": [{"i": 3}], resume.ON_STOP: marker})
    assert got.runner.carrying_ending
    assert got.said == ["s0", "s1", "s2"]               # on_stop from its start, no script line
    if not ends:
        assert got.error is None
        return
    assert isinstance(got.error, Stopped)
    assert str(got.error) and len(str(got.error)) <= resume.MESSAGE_MOST
    assert got.error.final is False and not getattr(got.error, "stay", False) and not getattr(got.error, "asked", False)
    assert getattr(got.error, "plan_rule", False) is bool(marker.get("plan_rule"))


def test_frames_of_the_marker_are_read_as_numbers() -> None:
    marker: dict[str, Any] = {"why": "end", "path": [{"i": "two", "turn": "x"}, 7, {"i": 1.0, "farm_minutes": "q"},
                                                       {"i": 2, "xp_goal": {"goal": 100, "lose": 50}}]}
    cause = resume.on_stop_cause({resume.ON_STOP: marker})
    # a number that is not one is left out; what a line keeps in its frame (an XP loser's goal) stays as it was
    assert cause is not None and cause["path"] == [{}, {"i": 1}, {"i": 2, "xp_goal": {"goal": 100, "lose": 50}}]


def test_a_marker_on_a_script_that_has_no_on_stop_still_ends_it_as_it_ended() -> None:
    row: dict[str, Any] = {"path": [{"i": 3}], resume.ON_STOP: {"why": "stopped", "message": "enough", "plan_rule": True, "path": []}}
    got = play(BODY, row=row)
    assert got.said == [] and isinstance(got.error, Stopped) and str(got.error) == "enough"


# ---------------------------------------------------------------- the ways the end of the lines may go
def test_a_game_lost_in_the_script_still_skips_on_stop_and_marks_nothing() -> None:
    got = play(TEXT, {"m2": GameLost("gone")})
    assert got.said == ["m0", "m1", "m2"] and got.places == []
    assert got.runner.ending is None


def test_another_character_in_the_game_skips_on_stop_too() -> None:
    got = play(TEXT, {"m0": WrongCharacter("someone else")})
    assert got.said == ["m0"] and isinstance(got.error, WrongCharacter) and got.runner.ending is None


def test_stop_pressed_inside_on_stop_ends_it_and_leaves_no_place() -> None:
    bot = CutBot()
    bot.cuts["s1"] = bot.stop_event.set
    got = play(TEXT, bot=bot)
    assert got.said == ["m0", "m1", "m2", "s0", "s1"]
    assert isinstance(got.error, Stopped) and "stopped by you" in str(got.error)
    assert got.runner.position() is None


def test_stop_pressed_in_the_script_does_not_run_on_stop() -> None:
    bot = CutBot()
    bot.cuts["m0"] = bot.stop_event.set
    got = play(TEXT, bot=bot)
    assert got.said == ["m0"] and isinstance(got.error, Stopped) and got.runner.ending is None and got.places == []


def test_a_line_of_on_stop_the_game_refuses_ends_what_is_left_of_it_as_before() -> None:
    first = play(TEXT, {"s0": GameLost("gone")})
    refusal = Stopped("I don't know who buys that")
    again = play(TEXT, {"s1": refusal}, row=first.row)
    assert again.said == ["s0", "s1"] and again.error is refusal


def test_a_line_of_on_stop_that_raises_a_stop_in_a_run_that_ended_by_itself_is_carried_on_too() -> None:
    first = play(TEXT, {"s1": Stopped("couldn't sell")})
    assert first.said == ["m0", "m1", "m2", "s0", "s1"] and isinstance(first.error, Stopped)
    # it ended with that Stop: the place kept is the last line begun, there is no further one
    assert first.row[resume.ON_STOP]["path"] == [{"i": 1}] and first.runner.position() is None


def test_on_stop_that_is_empty_when_carried_on_applies_the_end_the_script_had() -> None:
    row: dict[str, Any] = {"path": [{"i": 3}], resume.ON_STOP: {"why": "end", "path": [{"i": 0}]}}
    assert play(BODY, row=row).error is None


# ---------------------------------------------------------------- what is read again can fail without ending the cleaning up
def test_a_sound_line_that_fails_when_read_again_does_not_keep_on_stop_from_running(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_link: Any, _ids: str) -> None:
        raise AgentError("no_game")

    def accept(_link: Any, _ids: str) -> dict[str, Any]:
        return {}
    text = "on_stop\n  say s0\n  say s1\nend\nsound_mute 12677\nsay m0\nsay m1\n"
    monkeypatch.setattr(S.sounds, "mute", accept)
    first = play(text, {"s0": GameLost("gone")})
    monkeypatch.setattr(S.sounds, "mute", refuse)           # the game has just opened again: its agent says no
    again = play(text, row=first.row)
    assert again.said == ["s0", "s1"] and again.error is None
    assert any("STOPPED" in line for line, _speak in again.bot.logs)


def test_the_same_sound_line_in_the_script_itself_still_ends_it_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_link: Any, _ids: str) -> None:
        raise AgentError("no_game")
    monkeypatch.setattr(S.sounds, "mute", refuse)
    got = play("on_stop\n  say s0\nend\nsound_mute 12677\nsay m0\n")
    assert isinstance(got.error, Stopped) and got.said == ["s0"]      # (on_stop runs, then the Stop goes on)


def test_the_daily_stop_met_when_the_lines_are_read_again_does_not_keep_on_stop_from_running() -> None:
    text = "on_stop\n  say s0\n  say s1\nend\nend_at here\nsay m0\nsay m1\n"
    first = play(text, {"s0": GameLost("gone")})
    bot = CutBot()
    bot.check_raises = [DayOver("the day's farming is over")]
    again = play(text, row=first.row, bot=bot)
    assert again.said == ["s0", "s1"] and again.error is None


@pytest.mark.parametrize("error", [GameLost("gone"), GameBroken("frozen"), WrongCharacter("someone else"), AgentError("no_game"),
                                   OSError(10054, "reset")])
def test_a_game_that_goes_when_the_lines_are_read_again_is_not_swallowed(error: Exception) -> None:
    text = "on_stop\n  say s0\nend\nend_at here\nsay m0\n"
    first = play(text, {"s0": GameLost("gone")})
    bot = CutBot()
    bot.check_raises = [error]
    again = play(text, row=first.row, bot=bot)
    assert again.error is error and again.said == []


def test_stop_pressed_while_the_lines_are_read_again_ends_the_run() -> None:
    text = "on_stop\n  say s0\nend\nend_at here\nsay m0\n"
    first = play(text, {"s0": GameLost("gone")})
    bot = CutBot()
    bot.stop_event.set()
    again = play(text, row=first.row, bot=bot)
    assert isinstance(again.error, Stopped) and again.said == []


def test_a_cut_while_the_lines_are_read_again_keeps_the_row_it_began_from() -> None:
    text = "on_stop\n  say s0\nend\nend_at here\nsay m0\n"
    first = play(text, {"s0": GameLost("gone")})
    bot = CutBot()
    bot.check_raises = [GameLost("again")]
    again = play(text, row=first.row, bot=bot)
    assert isinstance(again.error, GameLost) and again.places == [] and again.runner.position() is None



def test_lines_of_on_stop_that_set_how_the_run_ends_are_read_again_before_the_saved_line() -> None:
    text = ("on_stop\n  end_at here\n  say s1\n  say s2\nend\nend_at start\nsay m0\n")
    first = play(text, {"s2": GameLost("gone")})
    again = play(text, row=first.row)
    assert again.said == ["s2"] and again.error is None
    assert again.bot.end_place == ("here",)             # the line of on_stop came after the script's own end_at, as it did


def test_the_goal_an_xp_loser_line_of_on_stop_keeps_in_its_place_is_carried_on(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "on_stop\n  say s0\n  lose_xp\n  say s2\nend\nsay m0\n"
    goal = {"goal": 100, "lose": 50, "level": 9}
    cut: list[dict[str, Any] | None] = []
    seen: list[Any] = []
    first_bot = CutBot()

    def activity(_b: Any, _kind: str, _check: bool, opts: dict[str, Any]) -> None:
        place = opts["place"]
        if "xp_goal" in place:
            seen.append(place["xp_goal"])             # carried on: what the line fixed before is still there
            return
        place["xp_goal"] = goal
        runner = first_bot.runner
        assert runner is not None
        cut.append(copy.deepcopy(runner.position()))
        raise GameLost("gone")
    monkeypatch.setattr(S.activities, "run", activity)
    first = play(text, bot=first_bot)
    assert isinstance(first.error, GameLost) and cut[0] is not None
    assert cut[0][resume.ON_STOP]["path"] == [{"i": 1, "xp_goal": goal}]
    again = play(text, row=cut[0])
    assert again.error is None and seen == [goal] and again.said == ["s2"]


def test_a_login_line_is_still_refused_inside_on_stop() -> None:
    with pytest.raises(S.ScriptError, match="first command"):
        S.parse("on_stop\n  login\nend\nsay m0\n")


def test_the_login_line_that_opens_the_script_is_read_again_and_changes_nothing() -> None:
    text = "login\n" + ON_STOP + BODY
    first = play(text, {"s1": GameLost("gone")})
    again = play(text, row=first.row)
    assert again.said == ["s1", "s2"] and again.error is None
