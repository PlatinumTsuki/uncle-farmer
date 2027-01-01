"""Carrying on an interrupted run (engine/resume.py): the saved rows, the script's place (the line,
a loop's turn, an if's branch, a farm's progress) and the run's end deciding whether it is kept."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from conftest import Clock, as_bot, returning
from test_script import FakeBot
from unclefarmer.engine import resume, script as S
from unclefarmer.engine.botparts.base import GameLost, Stopped, WrongCharacter
from unclefarmer.engine.botparts.farming import FarmingMixin
from unclefarmer.engine.botparts.health import HealthMixin
from unclefarmer.engine.runner import Run

LOOP = """stop_when minutes >= 300 : time limit reached
set n = 1
repeat
  set n = n + 1
  farm map=5121 minutes=30
  farm map=5361 minutes=30 kills=100
end
"""


class Halt(Exception):
    pass


class PlaceBot(FakeBot):
    """Farms record the runner's place, and the run is cut off at the chosen farm."""

    def __init__(self, halt_at: int, **kw: Any) -> None:
        super().__init__(**kw)
        self.halt_at = halt_at
        self.runner: S.Runner | None = None
        self.place: dict[str, Any] | None = None

    def farm(self, mid: int, **kw: Any) -> None:
        super().farm(mid, **kw)
        if len([c for c in self.calls if c[0] == "farm"]) == self.halt_at:
            assert self.runner is not None
            self.kills += 7              # this farm's kills so far
            self.place = self.runner.position()
            raise Halt()


def cut_off(text: str, halt_at: int, **kw: Any) -> tuple[PlaceBot, dict[str, Any]]:
    bot = PlaceBot(halt_at, **kw)
    runner = S.Runner(as_bot(bot), text)
    bot.runner = runner
    with pytest.raises(Halt):
        runner.run()
    assert bot.place is not None
    return bot, bot.place


def farms(bot: FakeBot) -> list[tuple[int, dict[str, Any]]]:
    return [(c[1], c[2]) for c in bot.calls if c[0] == "farm"]


# ---------------------------------------------------------------- the saved rows
def test_a_row_is_saved_read_and_cleared() -> None:
    resume.save("Hero--S1--1", {"item": "plan:Night", "text": "abc", "path": [{"i": 2}]})
    row = resume.get("Hero--S1--1")
    assert row is not None and row["path"] == [{"i": 2}] and row["day"]
    resume.clear("Hero--S1--1")
    assert resume.get("Hero--S1--1") is None


def test_only_todays_rows_are_pending_and_older_ones_are_forgotten() -> None:
    resume.save("Hero--S1--1", {"item": "plan:Night", "text": "abc", "day": "2026-11-21"})
    resume.save("Bob--S1--2", {"item": "script:Loop", "text": "def", "day": "2026-11-22"})
    assert [k for k, _row in resume.pending("2026-11-22")] == ["Bob--S1--2"]
    assert resume.get("Hero--S1--1") is None


def test_item_of_reads_the_plan_or_script() -> None:
    assert resume.item_of({"item": "plan:Night farm"}) == ("plan", "Night farm")
    assert resume.item_of({"item": "tool:dungeon"}) is None
    assert resume.item_of({}) is None


# ---------------------------------------------------------------- the script's place
def test_the_place_inside_a_loop_says_the_line_the_turn_and_the_farms_progress() -> None:
    _bot, place = cut_off(LOOP, halt_at=4, kills=0)       # turn 2, its second farm
    path = place["path"]
    assert path[0]["i"] == 2 and path[0]["turn"] == 2      # the repeat, on its second turn
    assert path[1]["i"] == 2                               # the second farm of the turn
    assert path[1]["farm_kills"] == 7 and path[1]["farm_minutes"] >= 0
    assert place["vars"]["n"] == 3 and place["kills"] == 7


def test_carrying_on_goes_straight_to_the_saved_farm_with_what_is_left() -> None:
    _bot, place = cut_off(LOOP, halt_at=4, kills=0)
    place["path"][1]["farm_minutes"] = 12.0
    place["minutes"] = 95.0
    bot = FakeBot(kills=0)
    runner = S.Runner(as_bot(bot), LOOP.replace("repeat", "repeat 2"))
    runner.resume_from(place)
    runner.run()
    done = farms(bot)
    assert done[0][0] == 5361                               # no Wolf Prairie first
    assert done[0][1]["minutes"] == pytest.approx(18.0)     # 30 less the 12 already farmed
    assert done[0][1]["kills"] == 93                        # 100 less the 7 already made
    assert len(done) == 1                                   # it was turn 2 of 2
    assert runner.vars["n"] == 3                            # the set lines on the way were not run again
    assert bot.watches                                      # ... but the time limit was
    assert runner.names()["minutes"] == pytest.approx(95.0)


def test_a_farm_already_done_when_carried_on_is_left_out() -> None:
    _bot, place = cut_off(LOOP, halt_at=1, kills=0)
    place["path"][-1]["farm_minutes"] = 31.0
    bot = FakeBot()
    runner = S.Runner(as_bot(bot), LOOP.replace("repeat", "repeat 1"))
    runner.resume_from(place)
    runner.run()
    assert [mid for mid, _kw in farms(bot)] == [5361]


def test_carrying_on_inside_an_if_keeps_the_branch_it_had_taken() -> None:
    text = "if kills >= 1000\n  farm map=5121\nelse\n  farm map=5361 minutes=20\n  farm map=5281\nend\n"
    _bot, place = cut_off(text, halt_at=1)
    assert place["path"][0]["branch"] == 1
    bot = FakeBot(kills=5000)          # the condition says otherwise now: the branch stays
    runner = S.Runner(as_bot(bot), text)
    runner.resume_from(place)
    runner.run()
    assert [mid for mid, _kw in farms(bot)] == [5361, 5281]


def test_no_place_while_nothing_runs() -> None:
    assert S.Runner(as_bot(FakeBot()), LOOP).position() is None


# ---------------------------------------------------------------- the run's end
def quiet(*_args: object) -> None:
    pass


def make_run(kind: str = "plan") -> Run:
    run = Run("farm map=5121\n", "Night", 1, quiet, quiet)
    run.kind = kind
    run.profile = "Hero--S1--1"
    run.script = S.Runner(as_bot(FakeBot()), run.text)
    resume.save("Hero--S1--1", {"item": "plan:Night", "text": resume.fingerprint(run.text)})
    return run


@pytest.mark.parametrize(("lost", "closing", "by_itself", "kept"), [
    (True, False, False, True),       # the game was lost
    (False, True, False, True),       # Uncle Farmer closed under it
    (False, False, False, False),     # Stop, or a failure that carrying on would repeat
    (False, False, True, False),      # it finished
    (True, False, True, False),
])
def test_the_place_is_kept_only_when_the_run_did_not_end(lost: bool, closing: bool, by_itself: bool,
                                                          kept: bool) -> None:
    run = make_run()
    run.game_lost, run.app_closing, run.ended_by_itself = lost, closing, by_itself
    run._settle_place()          # pyright: ignore[reportPrivateUsage]
    assert (resume.get("Hero--S1--1") is not None) is kept
    run.save_place()             # nothing is saved once the end has decided
    assert (resume.get("Hero--S1--1") is not None) is kept


def test_tools_and_errands_keep_no_place() -> None:
    assert not make_run("tool").keeps_place()
    assert make_run("script").keeps_place()


def test_an_edited_plan_starts_from_its_beginning() -> None:
    run = make_run()
    run.resume_row = {"text": "another version", "path": [{"i": 3}]}
    script = S.Runner(as_bot(FakeBot()), run.text)
    run._take_place(script)      # pyright: ignore[reportPrivateUsage]
    assert run.resume_row is None and script.ahead == []


def test_a_lost_game_is_not_guarded_and_keeps_its_place() -> None:
    run = make_run()
    reason = run._stopped(GameLost("the game can't be read: noworld: gone"))   # pyright: ignore[reportPrivateUsage]
    assert run.game_lost and run.failed and not run.ended_by_itself
    assert "noworld" in reason


class EndBot:
    """A bot whose game goes while the run ends: guarding it finds that out."""

    def __init__(self, gone: Exception) -> None:
        self.gone = gone

    def check_game(self, force: bool = False) -> None: ...

    def defend(self) -> None:
        raise self.gone

    def finish(self) -> None:
        raise self.gone


def test_a_game_lost_while_the_run_ends_is_a_lost_game_not_a_finished_run() -> None:
    # an MP "wait" whose logging back in failed: the run stopped, and guarding found the game gone.
    # Swallowed, it made a run that ended by itself: the After list, the after-stop action (close
    # the game, shut the PC down) and the place cleared
    run = make_run()
    run.bot = EndBot(GameLost("the game can't be read: noworld: gone", connection=True))  # type: ignore[assignment]
    run._stopped(Stopped("Could not log back in after the wait"))   # pyright: ignore[reportPrivateUsage]
    assert run.game_lost and run.lost_connection and run.failed and not run.ended_by_itself


def test_another_character_come_in_while_the_run_ends_does_nothing_more() -> None:
    run = make_run()
    run.bot = EndBot(WrongCharacter("another character is in this game now"))  # type: ignore[assignment]
    run._stopped(Stopped("stuck"))                                  # pyright: ignore[reportPrivateUsage]
    assert run.other_character and run.failed and not run.ended_by_itself and not run.game_lost


# ---------------------------------------------------------------- the results of a run carried on
def test_a_run_carried_on_reports_all_its_parts_added_up(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import stats
    monkeypatch.setattr(stats, "RESULTS", str(tmp_path))
    first = {"kind": "farming", "character": "Hero", "run": "Night", "start": "2026-11-22 01:00:00",
             "minutes": 30.0, "kills": 100, "arnebia": 5000}
    second = dict(first, start="2026-11-22 01:31:00", minutes=20.0, kills=60, arnebia=3000, chain=first["start"])
    other = dict(first, start="2026-11-22 05:00:00", kills=999)       # another run that day
    lines = "\n".join(stats.json.dumps(r) for r in (first, second, other)) + "\n"
    (tmp_path / "Hero.jsonl").write_text(lines, encoding="utf-8")
    third = dict(first, start="2026-11-22 02:00:00", minutes=10.0, kills=40, arnebia=1000, chain=first["start"])
    whole, parts = stats.whole_run(third)
    assert parts == 3 and whole["kills"] == 200 and whole["minutes"] == 60.0 and whole["arnebia"] == 9000
    assert stats.whole_run(other) == (other, 1)


def test_a_file_held_by_another_program_is_not_written_over(monkeypatch: pytest.MonkeyPatch) -> None:
    # two games saving every 20 s: a read that failed a moment (an antivirus, a backup) used to
    # write back only our row, and the other characters' places and restarts were gone
    from unclefarmer import jsonio
    resume.save("Hero--S1--1", {"item": "plan:Night", "text": "x"})
    resume.note_restart("Hero--S1--1")
    real = jsonio.read

    def held(path: str, default: Any = None, **kw: Any) -> Any:
        raise OSError("being used by another process")
    monkeypatch.setattr(jsonio, "read", held)
    resume.save("Bob--S1--2", {"item": "plan:Day", "text": "y"})
    resume.note_restart("Bob--S1--2")
    monkeypatch.setattr(jsonio, "read", real)
    assert resume.get("Hero--S1--1") is not None and resume.restarts_today("Hero--S1--1") == 1


def test_the_places_of_the_before_farming_list_are_kept_in_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run opened again after Uncle Farmer was closed must still know what its list's steps fixed."""
    run = make_run()
    assert run.script is not None
    monkeypatch.setattr(run.script, "position", returning({"path": [{"i": 2}]}))
    run.before_places = {"1:lose_xp": {"xp_goal": {"goal": 100, "lose": 50, "level": 9}}}
    run.save_place()
    row = resume.get("Hero--S1--1")
    assert row is not None
    assert row.get("before_places") == run.before_places


@pytest.mark.parametrize("without", [["hp"], []])
def test_the_potions_a_practice_was_for_are_kept_in_the_place(
        monkeypatch: pytest.MonkeyPatch, without: list[str]) -> None:
    """Cut while practising in a secret room for want of potions: the place says so, for the run
    carried on to stop for them again."""
    run = make_run()
    assert run.script is not None
    monkeypatch.setattr(run.script, "position", returning({"path": [{"i": 2}]}))
    run.bot = as_bot(SimpleNamespace(practising_without=without))
    run.save_place()
    row = resume.get("Hero--S1--1")
    assert row is not None
    assert row.get("potions_out") == (without or None)


class PractisingBot(FakeBot):
    """A farm runs 20 minutes, the potions run out, two hours are practised in a secret room through
    the real end of a farm, and the run is cut there."""

    def __init__(self) -> None:
        super().__init__()
        self.clock = Clock()
        self.farm_over_at: float | None = None
        self.runner: S.Runner | None = None
        self.place: dict[str, Any] | None = None

    def farm(self, mid: int, **kw: Any) -> None:
        super().farm(mid, **kw)
        self.clock.now += 20 * 60
        gone = Stopped("out of red potions - stopping", final=True)
        gone.practise = "hp"
        FarmingMixin._farm_over(as_bot(self), mid, gone)  # pyright: ignore[reportPrivateUsage, reportArgumentType]

    def _practise_instead(self, kind: str) -> None:
        self.clock.now += 120 * 60
        assert self.runner is not None
        self.place = self.runner.position()
        raise Halt()


def test_the_practice_after_a_farm_is_no_farming_time() -> None:
    """Carried on, the line still has what was left to farm: it isn't passed over as done."""
    text = "farm map=5121 minutes=60\n"
    bot = PractisingBot()
    bot.runner = S.Runner(as_bot(bot), text)
    with pytest.raises(Halt):
        bot.runner.run()
    assert bot.place is not None and bot.place["path"][0]["farm_minutes"] == pytest.approx(20.0)
    carried = FakeBot()
    runner = S.Runner(as_bot(carried), text)
    runner.resume_from(bot.place)
    runner.run()
    assert farms(carried)[0][1]["minutes"] == pytest.approx(40.0)


def test_an_earlier_farms_practice_doesnt_cut_a_later_farms_minutes() -> None:
    bot = PractisingBot()
    bot.farm_over_at = bot.clock.time() - 500.0          # (left from a farm before this line began)
    bot.farm = returning(None)                           # type: ignore[method-assign]
    runner = S.Runner(as_bot(bot), "farm map=5121 minutes=60\n")
    seen: list[dict[str, Any]] = []

    def farming(_mid: int, **_kw: Any) -> None:
        bot.clock.now += 10 * 60
        place = runner.position()
        assert place is not None
        seen.append(place)
    bot.farm = farming                                   # type: ignore[method-assign]
    runner.run()
    assert seen[0]["path"][0]["farm_minutes"] == pytest.approx(10.0)


def test_the_potions_mark_outlives_a_carry_on_cut_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run carried on and cut again before the potion stop (a server restarting twice): the place
    still says which potions it carried, so the empty bag still stops it."""
    run = make_run()
    assert run.script is not None
    bot = SimpleNamespace(_potions_had={}, practising_without=[])

    def had_potions(kinds: list[str]) -> None:
        HealthMixin.had_potions(as_bot(bot), kinds)  # pyright: ignore[reportArgumentType]
    bot.had_potions = had_potions
    run.bot = as_bot(bot)
    run.resume_row = {"item": "plan:Night", "text": resume.fingerprint(run.text), "path": [{"i": 0}],
                      "potions_out": ["hp"]}
    run._take_place(run.script)  # pyright: ignore[reportPrivateUsage]
    assert bot._potions_had == {"hp": True}
    monkeypatch.setattr(run.script, "position", returning({"path": [{"i": 0}]}))
    run.save_place()
    row = resume.get("Hero--S1--1")
    assert row is not None and row.get("potions_out") == ["hp"]


@pytest.mark.parametrize("row", [None, {"text": "another version"}])
def test_a_fresh_start_takes_the_character_s_kept_place(row: dict[str, Any] | None) -> None:
    # (kept from before, when it waited for its account: should this run be lost before its first save,
    # it must not carry on from the earlier run's place)
    run = make_run()
    resume.save("Hero--S1--1", {"item": "plan:Night", "text": resume.fingerprint(run.text), "minutes": 55.0})
    run.resume_row = row
    run._take_place(S.Runner(as_bot(FakeBot()), run.text))     # pyright: ignore[reportPrivateUsage]
    assert resume.get("Hero--S1--1") is None


def test_a_run_carried_on_keeps_its_place_as_it_takes_it() -> None:
    run = make_run()
    run.resume_row = {"item": "plan:Night", "text": resume.fingerprint(run.text), "path": []}
    run._take_place(S.Runner(as_bot(FakeBot()), run.text))     # pyright: ignore[reportPrivateUsage]
    assert resume.get("Hero--S1--1") is not None
