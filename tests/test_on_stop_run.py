# pyright: reportPrivateUsage=false
"""A run cut off while its script's on_stop block runs, at the level of the Run (engine/runner.py): the place
kept in the file, what the run's end makes of it, and the run carried on from it. The real Run and the real
script Runner against a bot that records what it is asked (no game)."""

from __future__ import annotations

import copy
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import as_bot, returning
from test_on_stop_resume import CutBot
from unclefarmer import daily, settings
from unclefarmer.engine import deadserver, resume, script as S, teamlead, triggers
from unclefarmer.engine.botparts.base import DayOver, GameBroken, GameLost, Stopped, WrongCharacter
from unclefarmer.engine.runner import Run
from unclefarmer.link import AgentError

KEY = settings.character_profile("Hero", 1, "S1")
OTHER = settings.character_profile("Bob", 2, "S1")
BODY = "say m0\nsay m1\nsay m2\n"
ON_STOP = "on_stop\n  say s0\n  say s1\n  say s2\nend\n"
TEXT = ON_STOP + BODY
FARMING = ON_STOP + "farm map=5121 minutes=10\nsay m1\n"
GONE = "the game went"


def quiet(*_args: object) -> None:
    pass


class RunBot(CutBot):
    """What Run.run asks of its bot besides what a script does."""

    def __init__(self, run: Run, cuts: dict[str, Any] | None = None, farmed: bool = False,
                 p: dict[str, Any] | None = None, **kw: Any) -> None:
        super().__init__(cuts, **kw)
        self.farmed = farmed
        self.run = run
        self.stop_event = run.stop_event
        self.start_place = (5121, 10, 20)
        self.start_name: str | None = "Wolf Prairie"
        self.team_at_end = False
        self.finish_calls = 0
        self.defend_calls = 0
        self.finish_raises: list[BaseException] = []
        self.defend_raises: list[BaseException] = []
        self.game_check: BaseException | None = None     # what check_game(force=True) finds
        self.before: list[str] = []
        self.p: dict[str, Any] = dict(p or {})

    def current(self) -> S.Runner | None:
        return self.run.script

    def check_game(self, force: bool = False) -> None:
        if force and self.game_check is not None:
            raise self.game_check

    def finish(self) -> None:
        self.finish_calls += 1
        if self.finish_raises:
            raise self.finish_raises.pop(0)

    def defend(self) -> None:
        self.defend_calls += 1
        if self.defend_raises:
            raise self.defend_raises.pop(0)

    def level_before_start(self) -> None:
        self.before.append("level")

    def drop_before_start(self) -> None:
        self.before.append("drop")


class Played:
    def __init__(self, run: Run, bot: RunBot, spoken: list[str]) -> None:
        self.run, self.bot, self.spoken = run, bot, spoken

    @property
    def said(self) -> list[str]:
        return self.bot.said

    @property
    def row(self) -> dict[str, Any] | None:
        return resume.get(KEY)


def session(monkeypatch: pytest.MonkeyPatch, text: str, cuts: dict[str, Any] | None = None,
            row: dict[str, Any] | None = None, kind: str = "script", settle: bool = False,
            profile: str = KEY, **kw: Any) -> tuple[Run, RunBot, list[str]]:
    """A Run of the text whose game is pretended: not started yet (go). settle: what the check of the
    server finds when the run stopped on a plain Stop (a dead server, or not)."""
    spoken: list[str] = []

    def on_log(line: str, speak: bool, _run: Run) -> None:
        if speak:
            spoken.append(line)
    run = Run(text, "Night", 1, on_log, quiet)
    run.kind, run.profile, run.resume_row = kind, profile, row
    bot = RunBot(run, cuts, **kw)

    def start(self: Run, _app: dict[str, Any]) -> RunBot:
        self.bot = as_bot(bot)
        self.character = "Hero"
        return bot
    monkeypatch.setattr(Run, "_start", start)
    monkeypatch.setattr(deadserver, "settle", returning(settle))
    return run, bot, spoken


def go(run: Run, bot: RunBot, spoken: list[str]) -> Played:
    run.run()
    run.stop_event.set()           # (the thread keeping the place stops)
    return Played(run, bot, spoken)


def play(monkeypatch: pytest.MonkeyPatch, text: str, cuts: dict[str, Any] | None = None, **kw: Any) -> Played:
    return go(*session(monkeypatch, text, cuts, **kw))


def wire(stop: Stopped, **flags: Any) -> Stopped:
    for name, value in flags.items():
        setattr(stop, name, value)
    return stop


# ---------------------------------------------------------------- a cut inside on_stop keeps a marked place
def test_a_game_lost_inside_on_stop_keeps_the_marked_place(monkeypatch: pytest.MonkeyPatch) -> None:
    got = play(monkeypatch, TEXT, {"s1": GameLost(GONE, connection=True)})
    assert got.run.game_lost and not got.run.ended_by_itself and got.run.failed
    row = got.row
    assert row is not None and row["item"] == "script:Night" and row["text"] == resume.fingerprint(TEXT)
    cause = resume.on_stop_cause(row)
    assert cause is not None and cause["why"] == "end" and cause["path"] == [{"i": 1}]
    assert row["path"] == [{"i": 3}] and row["start"][:3] == [5121, 10, 20]


@pytest.mark.parametrize("error", [AgentError("no_game"), OSError(10054, "reset")])
def test_a_lost_connection_inside_on_stop_keeps_the_marked_place(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    got = play(monkeypatch, TEXT, {"s2": error})
    assert got.run.game_lost
    row = got.row
    assert row is not None and resume.on_stop_cause(row) is not None


def test_closing_the_app_inside_on_stop_keeps_the_marked_place_of_the_line_about_to_begin(
        monkeypatch: pytest.MonkeyPatch) -> None:
    run, bot, spoken = session(monkeypatch, TEXT)

    def close() -> None:
        run.app_closing = True
        run.stop()
    bot.cuts["s1"] = close
    go(run, bot, spoken)
    cause = resume.on_stop_cause(resume.get(KEY) or {})
    # the line after s1 was kept as it began (the Stop is noticed at its check): a resume runs it, not s1 again
    assert cause is not None and cause["path"] == [{"i": 2}]
    assert bot.said == ["m0", "m1", "m2", "s0", "s1"]


def test_stop_pressed_inside_on_stop_leaves_no_place(monkeypatch: pytest.MonkeyPatch) -> None:
    run, bot, spoken = session(monkeypatch, TEXT)
    bot.cuts["s1"] = run.stop
    got = go(run, bot, spoken)
    assert got.row is None and not run.game_lost
    assert got.said == ["m0", "m1", "m2", "s0", "s1"]


def test_another_character_inside_on_stop_keeps_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    got = play(monkeypatch, TEXT, {"s1": WrongCharacter("someone else is in the game")})
    assert got.run.failed and got.run.end_kind == "player" and got.row is None


def test_a_game_lost_in_the_script_marks_nothing_and_skips_on_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    got = play(monkeypatch, TEXT, {"m1": GameLost(GONE)})
    assert got.run.game_lost and got.said == ["m0", "m1"]
    assert got.row is None or resume.on_stop_cause(got.row) is None


def test_an_ordinary_end_leaves_no_place(monkeypatch: pytest.MonkeyPatch) -> None:
    got = play(monkeypatch, TEXT)
    assert got.run.ended_by_itself and got.row is None and got.bot.finish_calls == 1


# ---------------------------------------------------------------- the run carried on from it
def test_the_run_carried_on_inside_on_stop_runs_the_rest_and_ends_as_a_finished_run(monkeypatch: pytest.MonkeyPatch) -> None:
    first = play(monkeypatch, TEXT, {"s1": GameLost(GONE)})
    again = play(monkeypatch, TEXT, row=first.row)
    assert again.run.carried_in_on_stop
    assert again.said == ["s1", "s2"]
    assert again.run.ended_by_itself and not again.run.failed and again.bot.finish_calls == 1
    assert again.row is None
    assert any("carrying on the end of Night" in line for line in again.spoken)


def test_an_older_row_is_carried_on_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    old: dict[str, Any] = {"item": "script:Night", "text": resume.fingerprint(TEXT), "path": [{"i": 1}], "vars": {},
                           "minutes": 1.0}
    again = play(monkeypatch, TEXT, row=old)
    assert not again.run.carried_in_on_stop
    assert again.said == ["m1", "m2", "s0", "s1", "s2"]
    assert any("carrying on the interrupted run of Night" in line for line in again.spoken)


def test_an_older_row_loads_and_survives_a_save_unchanged() -> None:
    old: dict[str, Any] = {"item": "script:Night", "text": "abc", "path": [{"i": 1, "turn": 2}], "vars": {"n": 3},
                           "minutes": 4.5, "kills": 7, "before_done": True, "stage": "after", "after_done": ["x"],
                           "start": [5121, 10, 20, None], "chain": "2026-12-22 01:00:00", "day": daily.game_day()}
    resume.save(KEY, old)
    got = resume.get(KEY)
    assert got is not None and got == old and resume.on_stop_cause(got) is None
    resume.save(KEY, got)
    assert resume.get(KEY) == old


@pytest.mark.parametrize(("flags", "by_itself", "kind", "safety"), [
    ({}, True, "", True),
    ({"plan_rule": True}, True, "", False),
    ({"stay": True}, False, "called_away", True),
    ({"asked": True}, False, "called_away", True),
    ({"chain_end": "done"}, True, "done", True),
    ({"normal_end": True}, True, "", True),            # the drop time used up: expected, no alarm for it
])
def test_a_stop_carried_on_in_on_stop_ends_the_run_as_it_would_have(monkeypatch: pytest.MonkeyPatch, flags: dict[str, Any],
                                                                      by_itself: bool, kind: str, safety: bool) -> None:
    stop = wire(Stopped("the rule fired"), **flags)
    first = play(monkeypatch, TEXT, {"m1": stop, "s1": GameLost(GONE)})
    again = play(monkeypatch, TEXT, row=first.row)
    assert again.said == ["s1", "s2"]
    assert again.run.ended_by_itself is by_itself and again.run.end_kind == kind and again.run.safety_stop is safety
    assert again.run.expected_end is bool(flags.get("normal_end") or flags.get("asked"))
    assert again.run.why == "the rule fired"
    assert again.bot.defend_calls == 1                    # (guarded, as when the Stop is not carried on)
    assert (again.bot.finish_calls == 1) is not flags.get("stay", False)


def test_carried_on_a_run_that_had_not_farmed_stays_one_that_had_not(monkeypatch: pytest.MonkeyPatch) -> None:
    first = play(monkeypatch, TEXT, {"s1": GameLost(GONE)})
    cause = resume.on_stop_cause(first.row or {})
    assert cause is not None and cause["farmed"] is False
    again = play(monkeypatch, TEXT, row=first.row)
    assert again.bot.farmed is False and not again.run.farmed()


def after_list_recorder(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    ran: list[str] = []

    def run_stage(_bot: Any, stage: str, *_args: Any, **_kw: Any) -> list[Any]:
        ran.append(stage)
        return []
    monkeypatch.setattr(triggers, "run_stage", run_stage)
    return ran


def test_carried_on_a_run_that_had_farmed_stays_one_that_had(monkeypatch: pytest.MonkeyPatch) -> None:
    ran = after_list_recorder(monkeypatch)
    first = play(monkeypatch, TEXT, {"s1": GameLost(GONE)}, farmed=True)
    row = first.row
    assert row is not None and row[resume.ON_STOP]["farmed"] is True
    again = play(monkeypatch, TEXT, row=row)
    assert again.bot.farmed is True and again.run.farmed()
    assert ran == ["after"]                                # the After list comes after, as without the cut


def test_a_farm_line_of_on_stop_makes_the_run_one_that_farmed(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "on_stop\n  say s0\n  farm map=5121 minutes=2\n  say s2\nend\nsay m0\n"
    run, bot, spoken = session(monkeypatch, text, {"s2": GameLost(GONE)})
    real_farm = bot.farm

    def farm(mid: int, **kw: Any) -> None:
        real_farm(mid, **kw)
        bot.farmed = True                           # (what the bot sets as it gets to its map)
    bot.farm = farm                  # type: ignore[method-assign]
    got = go(run, bot, spoken)
    assert got.row is not None and got.row[resume.ON_STOP]["farmed"] is True


def preamble_recorder(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    def team(_bot: Any) -> None:
        calls.append("team")

    def before(_self: Run) -> None:
        calls.append("before")

    def talents(_bot: Any, _script: Any) -> None:
        calls.append("talents")

    def medals(_bot: Any) -> None:
        calls.append("medals")
    monkeypatch.setattr(teamlead, "at_start", team)
    monkeypatch.setattr(Run, "_before_farming", before)
    monkeypatch.setattr(Run, "_farming_talents", staticmethod(talents))
    monkeypatch.setattr(Run, "_farming_medals", staticmethod(medals))
    return calls


def test_a_run_carried_on_inside_on_stop_skips_the_preamble(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = preamble_recorder(monkeypatch)
    plain = {"skip_before_on_farm": False}
    first = go(*session(monkeypatch, FARMING, {"s1": GameLost(GONE)}, p=plain))
    assert calls == ["team", "before", "talents", "medals"]             # (a first part does them all)
    calls.clear()
    assert first.row is not None and resume.on_stop_cause(first.row) is not None
    again = go(*session(monkeypatch, FARMING, row=first.row, p=plain))
    assert calls == [] and again.bot.before == []
    assert again.run.before_farming_done and again.bot.team_at_end is True


def test_a_script_that_was_edited_since_starts_from_its_beginning(monkeypatch: pytest.MonkeyPatch) -> None:
    first = play(monkeypatch, TEXT, {"s1": GameLost(GONE)})
    again = play(monkeypatch, TEXT + "say m3\n", row=first.row)
    assert not again.run.carried_in_on_stop and again.said == ["m0", "m1", "m2", "m3", "s0", "s1", "s2"]


def test_a_row_saved_in_the_after_list_comes_first(monkeypatch: pytest.MonkeyPatch) -> None:
    row: dict[str, Any] = {"item": "script:Night", "text": resume.fingerprint(TEXT), "path": [], "stage": "after",
                           "after_done": [], resume.ON_STOP: {"why": "end", "farmed": True, "path": [{"i": 1}]}}
    ran = after_list_recorder(monkeypatch)
    again = play(monkeypatch, TEXT, row=row)
    assert again.run.carried_in_after and not again.run.carried_in_on_stop
    assert again.said == [] and ran == ["after"]


def test_a_place_read_as_the_lines_end_does_not_replace_the_one_on_stops_first_line_keeps() -> None:
    """The 20-second save reads the place on its own thread: when the script's lines end meanwhile, the
    script's thread keeps its place at on_stop's first line, and what the other thread read is older."""
    run = Run(TEXT, "Night", 1, quiet, quiet)
    run.kind, run.profile = "script", KEY
    bot = RunBot(run)
    script = S.Runner(as_bot(bot), TEXT)
    bot.runner = script
    run.script = script
    script.trail.append({"i": 2})
    first = [True]

    def minutes() -> float:
        if first[0]:
            first[0] = False
            script.ending = {"why": "end", "farmed": False, "upto": 3}      # the lines are over...
            script.trail[:] = [{"i": 0}]                                    # ...on_stop's first line begins...
            run.save_place()                                                # ...and keeps its place, at once
        return 0.0
    bot.minutes = minutes               # type: ignore[method-assign]
    script.unwinding = False
    run.save_place()
    row = resume.get(KEY)
    cause = resume.on_stop_cause(row or {})
    assert cause is not None and cause["path"] == [{"i": 0}] and (row or {})["path"] == [{"i": 3}]


def test_a_place_read_as_on_stop_ends_does_not_replace_the_one_that_says_it_is_done() -> None:
    run = Run(TEXT, "Night", 1, quiet, quiet)
    run.kind, run.profile = "script", KEY
    bot = RunBot(run)
    script = S.Runner(as_bot(bot), TEXT)
    bot.runner = script
    run.script = script
    script.ending = {"why": "end", "farmed": False, "upto": 3}
    script.trail.append({"i": 2})
    first = [True]

    def minutes() -> float:
        if first[0]:
            first[0] = False
            script.ending_done = True
            script.trail.clear()
            run.save_place()
        return 0.0
    bot.minutes = minutes               # type: ignore[method-assign]
    run.save_place()
    cause = resume.on_stop_cause(resume.get(KEY) or {})
    assert cause is not None and cause["path"] == [{"i": len(script.on_stop)}]


def test_a_place_read_while_nothing_moves_is_kept() -> None:
    run = Run(TEXT, "Night", 1, quiet, quiet)
    run.kind, run.profile = "script", KEY
    bot = RunBot(run)
    script = S.Runner(as_bot(bot), TEXT)
    bot.runner = script
    run.script = script
    script.trail.append({"i": 1})
    run.save_place()
    row = resume.get(KEY)
    assert row is not None and row["path"] == [{"i": 1}] and resume.on_stop_cause(row) is None


def test_the_rows_of_the_after_list_never_hold_the_marker() -> None:
    run = Run(TEXT, "Night", 1, quiet, quiet)
    run.kind, run.profile = "script", KEY
    bot = RunBot(run)
    script = S.Runner(as_bot(bot), TEXT)
    bot.runner = script
    run.script, run.stage = script, "after"
    script.run()
    assert script.position() is not None and resume.ON_STOP in (script.position() or {})
    run.save_place()
    row = resume.get(KEY)
    assert row is not None and row["stage"] == "after" and resume.ON_STOP not in row and row["path"] == []


# ---------------------------------------------------------------- the day's farming and on_stop
def farms_in_public(text: str, row: dict[str, Any] | None) -> bool:
    run = Run(text, "Night", 1, quiet, quiet)
    run.kind, run.resume_row = "script", row
    return run._farms_in_public()


def marked(text: str, **more: Any) -> dict[str, Any]:
    return {"item": "script:Night", "text": resume.fingerprint(text), "path": [{"i": 9}],
            resume.ON_STOP: {"why": "stopped", "farmed": True, "path": [{"i": 0}], **more}}


def test_the_day_over_does_not_keep_a_carried_on_stop_from_finishing() -> None:
    text = "sub idle\n  farm map=5121\nend\n" + ON_STOP + "farm map=5121 minutes=10\n"
    assert farms_in_public(text, None)                              # a first part is held to the day
    assert farms_in_public(text, {"item": "script:Night", "text": resume.fingerprint(text), "path": []})
    assert not farms_in_public(text, marked(text))                  # only on_stop is left: it farms nothing


def test_an_on_stop_that_farms_still_holds_the_run_to_the_day() -> None:
    text = "on_stop\n  farm map=5121 minutes=5\nend\nfarm map=5121 minutes=10\n"
    assert farms_in_public(text, marked(text))
    via_sub = "sub more\n  farm map=5121 minutes=5\nend\non_stop\n  call more\nend\nfarm map=5121 minutes=10\n"
    assert farms_in_public(via_sub, marked(via_sub))


def test_the_marker_of_another_script_does_not_count() -> None:
    text = ON_STOP + "farm map=5121 minutes=10\n"
    row = marked(text)
    row["text"] = resume.fingerprint("another script")
    assert farms_in_public(text, row)


def blocked_day(monkeypatch: pytest.MonkeyPatch) -> None:
    def plan(_app: dict[str, Any], now: Any = None) -> tuple[None, str]:
        return None, "05:00"                   # the day's stop has passed and the drop time hasn't reset
    monkeypatch.setattr(daily, "plan", plan)


def test_a_run_carried_on_in_on_stop_starts_after_the_daily_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    blocked_day(monkeypatch)
    text = ON_STOP + "farm map=5121 minutes=10\n"
    first = Run(text, "Night", 1, quiet, quiet)
    first.kind = "script"
    with pytest.raises(Stopped, match="the day's farming is over"):
        first._start({})                                      # a first part is blocked
    again = Run(text, "Night", 1, quiet, quiet)
    again.kind, again.resume_row = "script", marked(text)
    with pytest.raises(Exception) as got:                      # (it gets as far as looking for the game)
        again._start({})
    assert "the day's farming is over" not in str(got.value)


# ---------------------------------------------------------------- a Stop of the script judged a lost game afterwards
def judged(monkeypatch: pytest.MonkeyPatch, stop: Stopped, how: str, tick: bool = True, text: str = TEXT) -> Played:
    """The script ends on this Stop at m1 (its place kept just before, as the 20-second save would have done),
    on_stop runs whole, and the end finds the game gone as `how`: dead (the server), frozen, gone (it was
    gone as the run guarded its way out)."""
    run, bot, spoken = session(monkeypatch, text, settle=how == "dead")

    def cut() -> None:
        if tick:
            run.save_place()
        raise stop
    bot.cuts["m1"] = cut
    if how == "frozen":
        bot.game_check = GameBroken("the game stopped working")
    if how == "gone":
        bot.defend_raises = [GameLost(GONE)]
    return go(run, bot, spoken)


@pytest.mark.parametrize("how", ["dead", "frozen", "gone"])
def test_a_stop_judged_a_lost_game_afterwards_carries_the_script_on_where_it_was(monkeypatch: pytest.MonkeyPatch,
                                                                                  how: str) -> None:
    got = judged(monkeypatch, Stopped("couldn't respawn"), how)
    assert got.run.game_lost and not got.run.ended_by_itself
    assert got.said[:2] == ["m0", "m1"] and got.said[-3:] == ["s0", "s1", "s2"]      # on_stop did run
    row = got.row
    assert row is not None and resume.on_stop_cause(row) is None                     # the place of the script, not on_stop's
    assert row["path"] == [{"i": 1}] and row["day"]


def test_that_place_is_a_row_the_script_is_carried_on_from(monkeypatch: pytest.MonkeyPatch) -> None:
    first = judged(monkeypatch, Stopped("couldn't respawn"), "dead")
    again = play(monkeypatch, TEXT, row=first.row)
    assert not again.run.carried_in_on_stop and again.said == ["m1", "m2", "s0", "s1", "s2"]


def test_a_stop_judged_a_lost_game_before_any_place_was_kept_starts_over(monkeypatch: pytest.MonkeyPatch) -> None:
    got = judged(monkeypatch, Stopped("couldn't respawn"), "dead", tick=False)
    assert got.run.game_lost and got.row is None                       # no row at all: as for a run lost at its start


def test_a_carried_on_run_judged_lost_goes_back_to_the_row_it_began_from(monkeypatch: pytest.MonkeyPatch) -> None:
    old: dict[str, Any] = {"item": "script:Night", "text": resume.fingerprint(TEXT), "path": [{"i": 1}], "vars": {},
                           "minutes": 1.0, "kills": 2, "day": daily.game_day()}
    run, bot, spoken = session(monkeypatch, TEXT, {"m1": Stopped("couldn't respawn")}, row=old, settle=True)
    got = go(run, bot, spoken)
    assert got.run.game_lost and got.row is not None
    assert resume.on_stop_cause(got.row) is None and got.row["path"] == [{"i": 1}] and got.row["minutes"] == 1.0


@pytest.mark.parametrize("flags", [{"plan_rule": True}, {"stay": True}, {"asked": True}, {"chain_end": "done"}])
def test_a_stop_on_purpose_judged_a_lost_game_afterwards_keeps_the_place_of_on_stop(monkeypatch: pytest.MonkeyPatch,
                                                                                     flags: dict[str, Any]) -> None:
    got = judged(monkeypatch, wire(Stopped("the rule fired"), **flags), "gone")
    assert got.run.game_lost
    cause = resume.on_stop_cause(got.row or {})
    assert cause is not None and cause["why"] == "stopped" and cause["path"] == [{"i": 3}]      # on_stop was done


def test_the_daily_stop_judged_a_lost_game_afterwards_keeps_the_place_of_on_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    got = judged(monkeypatch, DayOver("the day's farming is over"), "gone")
    cause = resume.on_stop_cause(got.row or {})
    assert cause is not None and cause["why"] == "stopped" and cause["path"] == [{"i": 3}]
    assert cause[resume.ON_PURPOSE] is True


def test_a_game_lost_inside_on_stop_after_a_stop_keeps_the_place_of_on_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    got = play(monkeypatch, TEXT, {"m1": Stopped("couldn't respawn"), "s1": GameLost(GONE)})
    cause = resume.on_stop_cause(got.row or {})
    assert got.run.game_lost and cause is not None and cause["why"] == "stopped" and cause["path"] == [{"i": 1}]


def lost_as_on_stop_begins(monkeypatch: pytest.MonkeyPatch, stop: Stopped | None, error: BaseException,
                           tick: bool = True, text: str = TEXT) -> Played:
    """The script ends on this Stop at m1 (None: it ends by itself at its end), and the game is found lost at the
    very first check of on_stop: nothing of on_stop ran. The place of the script was kept just before (tick)."""
    run, bot, spoken = session(monkeypatch, text)

    def cut() -> None:
        if tick:
            run.save_place()
        bot.check_raises = [error]
        if stop is not None:
            raise stop
    bot.cuts["m1" if stop is not None else "m2"] = cut
    return go(run, bot, spoken)


@pytest.mark.parametrize("error", [GameLost(GONE), GameLost(GONE, connection=True), AgentError("no_game"),
                                   OSError(10054, "reset")])
def test_a_game_lost_at_the_first_check_of_on_stop_after_a_stop_carries_the_script_on(
        monkeypatch: pytest.MonkeyPatch, error: BaseException) -> None:
    """The Stop was a symptom of the lost game (found at once, before any line of on_stop could have lost it):
    the script is carried on in its own lines, where it was, as for a frozen game or a dead server."""
    got = lost_as_on_stop_begins(monkeypatch, Stopped("couldn't respawn"), error)
    assert got.run.game_lost and not got.run.ended_by_itself and got.said == ["m0", "m1"]
    row = got.row
    assert row is not None and resume.on_stop_cause(row) is None and row["path"] == [{"i": 1}] and row["day"]


def test_that_script_is_carried_on_in_its_lines_and_runs_on_stop_after_them(monkeypatch: pytest.MonkeyPatch) -> None:
    first = lost_as_on_stop_begins(monkeypatch, Stopped("couldn't respawn"), GameLost(GONE, connection=True))
    again = play(monkeypatch, TEXT, row=first.row)
    assert not again.run.carried_in_on_stop and again.said == ["m1", "m2", "s0", "s1", "s2"]
    assert again.run.ended_by_itself and again.row is None


def test_a_game_lost_at_the_first_check_of_on_stop_before_any_place_was_kept_starts_over(
        monkeypatch: pytest.MonkeyPatch) -> None:
    got = lost_as_on_stop_begins(monkeypatch, Stopped("couldn't respawn"), GameLost(GONE), tick=False)
    assert got.run.game_lost and got.row is None


@pytest.mark.parametrize("flags", [{"plan_rule": True}, {"stay": True}, {"asked": True}, {"chain_end": "done"}])
def test_a_game_lost_at_the_first_check_of_on_stop_after_a_stop_on_purpose_keeps_the_place_of_on_stop(
        monkeypatch: pytest.MonkeyPatch, flags: dict[str, Any]) -> None:
    got = lost_as_on_stop_begins(monkeypatch, wire(Stopped("the rule fired"), **flags), GameLost(GONE))
    cause = resume.on_stop_cause(got.row or {})
    assert got.run.game_lost and cause is not None and cause["why"] == "stopped" and cause["path"] == [{"i": 0}]


def test_a_game_lost_at_the_first_check_of_on_stop_after_the_daily_stop_keeps_the_place_of_on_stop(
        monkeypatch: pytest.MonkeyPatch) -> None:
    got = lost_as_on_stop_begins(monkeypatch, DayOver("the day's farming is over"), GameLost(GONE))
    cause = resume.on_stop_cause(got.row or {})
    assert cause is not None and cause["path"] == [{"i": 0}] and cause[resume.ON_PURPOSE] is True


def test_a_game_lost_at_the_first_check_of_on_stop_after_a_normal_end_keeps_the_place_of_on_stop(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """No Stop, nothing to be a symptom of: on_stop did not begin, and it is what is left to run."""
    got = lost_as_on_stop_begins(monkeypatch, None, GameLost(GONE))
    cause = resume.on_stop_cause(got.row or {})
    assert got.run.game_lost and got.said == ["m0", "m1", "m2"]
    assert cause is not None and cause["why"] == "end" and cause["path"] == [{"i": 0}]


def test_a_game_lost_in_the_first_line_of_on_stop_after_a_stop_keeps_the_place_of_on_stop(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Past the first check the line began: the game went during on_stop's own work, not before it."""
    got = play(monkeypatch, TEXT, {"m1": Stopped("couldn't respawn"), "s0": GameLost(GONE)})
    cause = resume.on_stop_cause(got.row or {})
    assert got.run.game_lost and got.said == ["m0", "m1", "s0"]
    assert cause is not None and cause["why"] == "stopped" and cause["path"] == [{"i": 0}]


def test_a_script_with_an_empty_on_stop_has_no_first_check_to_find_the_game_at(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing of on_stop to run: a game lost afterwards is judged as ever (here the end found the game gone)."""
    got = judged(monkeypatch, Stopped("couldn't respawn"), "gone", text=BODY)
    assert got.run.game_lost
    row = got.row
    assert row is not None and resume.on_stop_cause(row) is None and row["path"] == [{"i": 1}]


def test_a_game_lost_again_at_the_first_check_of_a_carried_on_on_stop_keeps_that_place(
        monkeypatch: pytest.MonkeyPatch) -> None:
    first = play(monkeypatch, TEXT, {"m1": Stopped("couldn't respawn"), "s1": GameLost(GONE)})
    run, bot, spoken = session(monkeypatch, TEXT, row=first.row)
    bot.check_raises = [GameLost(GONE)]                   # the very first check of the carried-on run
    got = go(run, bot, spoken)
    cause = resume.on_stop_cause(got.row or {})
    assert got.run.game_lost and cause is not None and cause["why"] == "stopped" and cause["path"] == [{"i": 1}]


def test_a_frozen_game_met_on_the_first_line_of_on_stop_after_a_stop_carries_the_script_on(
        monkeypatch: pytest.MonkeyPatch) -> None:
    run, bot, spoken = session(monkeypatch, TEXT)

    def cut() -> None:
        run.save_place()
        bot.check_raises = [GameBroken("the game stopped working")]
        raise Stopped("couldn't respawn")
    bot.cuts["m1"] = cut
    got = go(run, bot, spoken)
    assert run.game_lost and got.said == ["m0", "m1"]                   # on_stop's first check found the game frozen
    row = got.row
    assert row is not None and resume.on_stop_cause(row) is None and row["path"] == [{"i": 1}]


def test_a_frozen_game_met_inside_on_stop_after_a_normal_end_carries_on_inside_on_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    run, bot, spoken = session(monkeypatch, TEXT)

    def freeze() -> None:
        bot.check_raises = [GameBroken("the game stopped working")]
    bot.cuts["s0"] = freeze
    got = go(run, bot, spoken)
    cause = resume.on_stop_cause(got.row or {})
    assert run.game_lost and cause is not None and cause["why"] == "end" and cause["path"] == [{"i": 1}]


def test_a_run_that_only_carries_on_the_end_of_another_keeps_the_row_it_carries_on(monkeypatch: pytest.MonkeyPatch) -> None:
    first = play(monkeypatch, TEXT, {"m1": Stopped("couldn't respawn"), "s1": GameLost(GONE)})
    got = play(monkeypatch, TEXT, row=first.row, settle=True)           # the end finds the server dead
    assert got.run.game_lost
    cause = resume.on_stop_cause(got.row or {})
    assert cause is not None and cause["why"] == "stopped"             # it has no script lines to go back to


def test_a_stop_judged_a_lost_game_in_the_after_list_leaves_the_list_row() -> None:
    run = Run(TEXT, "Night", 1, quiet, quiet)
    run.kind, run.profile, run.stage, run.game_lost, run.symptom = "script", KEY, "after", True, True
    run.script = S.Runner(as_bot(RunBot(run)), TEXT)
    run.script.ending = {"why": "stopped"}
    resume.save(KEY, {"item": "script:Night", "text": "x", "stage": "after", "after_done": ["a"]})
    run.body_row = {"item": "script:Night", "text": "x", "path": [{"i": 1}]}
    run._settle_place()
    assert (resume.get(KEY) or {}).get("stage") == "after"


# ---------------------------------------------------------------- the end of a script that has no on_stop
def test_a_cut_on_the_way_to_the_end_place_of_a_script_with_no_on_stop_runs_none_of_it_again(
        monkeypatch: pytest.MonkeyPatch) -> None:
    run, bot, spoken = session(monkeypatch, BODY)
    bot.finish_raises = [GameLost(GONE)]
    got = go(run, bot, spoken)
    assert run.game_lost and bot.said == ["m0", "m1", "m2"]
    row = got.row
    assert row is not None and resume.on_stop_cause(row) is not None and row["path"] == [{"i": 3}]
    again = play(monkeypatch, BODY, row=row)
    assert again.said == [] and again.bot.finish_calls == 1 and again.run.ended_by_itself and again.row is None


# ---------------------------------------------------------------- what the file holds
def test_the_marked_row_keeps_what_the_run_needs_from_the_first_part(monkeypatch: pytest.MonkeyPatch) -> None:
    run, bot, spoken = session(monkeypatch, TEXT, {"s1": GameLost(GONE)})
    run.before_places = {"1:lose_xp": {"xp_goal": {"goal": 100, "lose": 50, "level": 9}}}
    run.before_farming_done = True
    run.tally = SimpleNamespace(chain="2026-12-22 01:00:00", started=0.0)         # type: ignore[assignment]
    monkeypatch.setattr(Run, "_wrap_up", quiet)
    go(run, bot, spoken)
    row = resume.get(KEY)
    assert row is not None and resume.on_stop_cause(row) is not None
    assert row["before_places"] == run.before_places and row["chain"] == "2026-12-22 01:00:00"
    assert row["start"] == [5121, 10, 20, "Wolf Prairie"] and row["before_done"] is True


def test_a_second_cut_keeps_the_start_the_chain_and_the_places_of_the_first_part(monkeypatch: pytest.MonkeyPatch) -> None:
    row = marked(TEXT, why="end", path=[{"i": 1}])
    row.update(start=[9999, 1, 2, "Elsewhere"], chain="2026-12-22 01:00:00", before_done=True,
               before_places={"1:lose_xp": {"xp_goal": {"goal": 1}}})
    resume.save(KEY, row)                                       # (the first part left it in the file)
    run, bot, spoken = session(monkeypatch, TEXT, {"s2": GameLost(GONE)}, row=row)
    tally = SimpleNamespace(chain=None, started=0.0)
    run.tally = tally                  # type: ignore[assignment]
    monkeypatch.setattr(Run, "_wrap_up", quiet)
    got = go(run, bot, spoken)
    assert bot.said == ["s1", "s2"]
    second = got.row
    assert second is not None and resume.on_stop_cause(second) is not None
    assert second["start"][:3] == [9999, 1, 2] and second["chain"] == "2026-12-22 01:00:00"
    assert second["before_places"] == {"1:lose_xp": {"xp_goal": {"goal": 1}}} and second["before_done"] is True
    assert bot.start_place == (9999, 1, 2) and tally.chain == "2026-12-22 01:00:00"


def test_the_marker_round_trips_through_the_rows_file(monkeypatch: pytest.MonkeyPatch) -> None:
    resume.save(OTHER, {"item": "script:Day", "text": "x", "path": [{"i": 2}], "mystery": {"kept": [1, 2]}})
    resume.note_restart(KEY)
    row = play(monkeypatch, TEXT, {"s1": GameLost(GONE)}).row
    assert row is not None
    resume.save(KEY, row)                                      # written back as it was read
    assert resume.get(KEY) == dict(row, day=row["day"])
    other = resume.get(OTHER)
    assert other is not None and other["mystery"] == {"kept": [1, 2]} and other["path"] == [{"i": 2}]
    assert resume.restarts_today(KEY) == 1                     # (saving places counts no restart)


def test_two_characters_keep_their_own_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    play(monkeypatch, TEXT, {"s1": GameLost(GONE)})
    other_run, other_bot, other_spoken = session(monkeypatch, TEXT, {"m1": Stopped("rule"), "s0": GameLost(GONE)},
                                                 profile=OTHER)
    go(other_run, other_bot, other_spoken)
    mine, theirs = resume.on_stop_cause(resume.get(KEY) or {}), resume.on_stop_cause(resume.get(OTHER) or {})
    assert mine is not None and mine["why"] == "end" and mine["path"] == [{"i": 1}]
    assert theirs is not None and theirs["why"] == "stopped" and theirs["path"] == [{"i": 0}]


def test_a_marked_row_of_an_earlier_game_day_is_forgotten_and_one_of_today_is_not(monkeypatch: pytest.MonkeyPatch) -> None:
    row = copy.deepcopy(play(monkeypatch, TEXT, {"s1": GameLost(GONE)}).row)
    assert row is not None
    resume.save(OTHER, dict(row, day="2026-11-01"))
    assert [key for key, _row in resume.pending()] == [KEY]
    assert resume.get(OTHER) is None


def test_a_login_that_fails_when_carrying_on_leaves_the_marked_row_where_it_was(monkeypatch: pytest.MonkeyPatch) -> None:
    row = play(monkeypatch, TEXT, {"s1": GameLost(GONE)}).row
    assert row is not None
    again = Run(TEXT, "Night", 1, quiet, quiet)
    again.kind, again.profile, again.resume_row = "script", KEY, row

    def refuse(_self: Run, _app: dict[str, Any]) -> None:
        raise Stopped("the server doesn't answer")
    monkeypatch.setattr(Run, "_start", refuse)
    monkeypatch.setattr(Run, "_wrap_up", quiet)
    again.run()
    assert resume.get(KEY) == row and resume.restarts_today(KEY) == 0


def test_a_run_that_is_not_a_plan_or_script_keeps_no_place(monkeypatch: pytest.MonkeyPatch) -> None:
    got = play(monkeypatch, TEXT, {"s1": GameLost(GONE)}, kind="tool")
    assert got.row is None and got.run.script is None


def test_the_script_a_step_of_a_list_runs_keeps_no_hook() -> None:
    bot = CutBot()
    runner = S.Runner(as_bot(bot), TEXT)
    assert runner.on_place is None
    runner.run()                         # (a step script: no place is kept inside it, as before)
    assert bot.said == ["m0", "m1", "m2", "s0", "s1", "s2"]


def test_the_thread_keeping_the_place_does_not_outlive_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    before = threading.active_count()
    play(monkeypatch, TEXT)
    assert threading.active_count() <= before + 1


# ---------------------------------------------------------------- the day written by Run, Autopilot
def test_a_day_script_of_autopilot_cut_in_its_after_steps_carries_on_there(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import autopilot
    calls = preamble_recorder(monkeypatch)
    steps = [triggers.step("script:one"), triggers.step("script:two"), triggers.step("script:three")]
    p: dict[str, Any] = {"trigger_sequences": {"after": {"steps": steps}}}
    text = autopilot.day_script(p, "farm map=5121 minutes=10\n", lambda action: "say step %s done\n" % action.removeprefix("script:"),
                                "the day of Hero")
    options = {"skip_before_on_farm": False}
    first = go(*session(monkeypatch, text, {"step two done": GameLost(GONE)}, p=options, farmed=True))
    assert first.run.game_lost and first.said == ["step one done", "step two done"]
    assert [c for c in first.bot.calls if c[0] == "farm"]            # the farming was done in that part
    calls.clear()
    row = first.row
    cause = resume.on_stop_cause(row or {})
    assert row is not None and cause is not None and cause["farmed"] is True and cause["path"][0]["i"] > 0

    again = go(*session(monkeypatch, text, row=row, p=options))
    assert again.said == ["step two done", "step three done"]
    assert not [c for c in again.bot.calls if c[0] == "farm"]         # not a second farm
    assert calls == [] and again.run.ended_by_itself and again.bot.finish_calls == 1 and again.row is None
