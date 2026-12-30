# pyright: reportPrivateUsage=false
"""The daily chores around a run: the tries a chore that can't finish gets at the start of plans and
scripts, what a "Must succeed" chores step fails on, the day's stop time falling while they are under
way, the chores of a run refused at its start, and an empty "only=" in a script."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from conftest import as_bot, failing, returning, stand_in

from test_chores import Entry, Game, bank_pages, cfg, world as world  # noqa: F401
from test_runner import FakeBot, FarmingRunner, make
from unclefarmer import daily, scan, settings
from unclefarmer.engine import activities, chorerules, chores, script, triggers
from unclefarmer.engine.botparts.base import DayOver, Respawned, Stopped
from unclefarmer.engine.runner import Run

LEFT = "not finished after 3 tries today"


def no_bank(game: type[Game]) -> Game:
    """A bank whose menu never comes: the chore can't finish."""
    return game({"none": [("Hero, welcome", None)]}, {"bank": "none"})


def start(g: Game, **over: Any) -> str:
    """The first chore's note, run as at the start of a plan (each call a new run, with its own bot)."""
    vars(g).pop("chores_tried", None)
    return chores.run(as_bot(g), cfg(**(over or {"bank": True})), start=True)[0][1]


def test_one_start_counts_one_try_however_often_its_chores_run(world: type[Game]) -> None:
    g = no_bank(world)
    for _step_then_box in range(2):                       # a Before farming step, then the box
        chores.run(as_bot(g), cfg(bank=True), start=True)
    assert chores.start_tries("Hero", cfg(bank=True), "bank") == 1
    assert "didn't come" in start(g) and chores.start_tries("Hero", cfg(bank=True), "bank") == 2


# ---------------------------------------------------------------------------------------- the tries
def test_a_chore_that_cannot_finish_gets_three_tries_at_the_start_of_runs(world: type[Game]) -> None:
    g = no_bank(world)
    for n in (1, 2, 3):
        assert "didn't come" in start(g) and chores.start_tries("Hero", cfg(bank=True), "bank") == n
    assert any("tries at the start of runs today" in line for line in g.lines)
    walks = len(g.talked)
    assert start(g).startswith(LEFT) and len(g.talked) == walks       # nothing walked to
    assert chores.due("Hero", cfg(bank=True), start=True) == []
    assert chores.due("Hero", cfg(bank=True)) == ["bank"]


def test_the_menu_always_tries(world: type[Game]) -> None:
    g = no_bank(world)
    for _i in range(3):
        start(g)
    note = chores.run(as_bot(g), cfg(bank=True))[0][1]
    assert "didn't come" in note and chores.start_tries("Hero", cfg(bank=True), "bank") == 3


def test_the_tries_are_the_game_days(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    g = no_bank(world)
    monkeypatch.setattr(daily, "game_day", stand_in(daily.game_day, lambda now=None: "2026-10-24"))
    for _i in range(3):
        start(g)
    monkeypatch.setattr(daily, "game_day", stand_in(daily.game_day, lambda now=None: "2026-10-25"))
    assert chores.due("Hero", cfg(bank=True), start=True) == ["bank"]
    assert "didn't come" in start(g) and chores.start_tries("Hero", cfg(bank=True), "bank") == 1


def test_a_chore_whose_setting_changed_is_tried_again(world: type[Game]) -> None:
    wrong = cfg(pet_rebirth=True, pet="Nobody")
    chores._count_start_try(as_bot(no_bank(world)), wrong, "pet_rebirth", daily.game_day())
    assert chores.start_tries("Hero", wrong, "pet_rebirth") == 1
    assert chores.start_tries("Hero", cfg(pet_rebirth=True, pet="Pixie mimi"), "pet_rebirth") == 0
    assert chores.start_tries("Hero", cfg(pet_rebirth=True, pet="Nobody", bank=True), "pet_rebirth") == 1


@pytest.mark.parametrize("saved", [None, 7, {"bank": 3}, {"bank": {"n": "3"}}, {"bank": {"n": 3}}])
def test_an_older_or_broken_list_counts_no_try(world: type[Game], saved: object) -> None:
    if saved is not None:
        chores.put("Hero", chores.START_TRIES, saved)
    assert chores.start_tries("Hero", cfg(bank=True), "bank") == 0


@pytest.mark.parametrize("cut, tries", [(Stopped("stopped by you", final=True), 0), (DayOver("it is late"), 0),
                                        (Respawned(), 1)])
def test_a_chore_cut_short_is_no_try_unless_it_died(
        world: type[Game], monkeypatch: pytest.MonkeyPatch, cut: Exception, tries: int) -> None:
    def cut_short(*_a: object) -> tuple[str, bool]:
        raise cut
    monkeypatch.setitem(chores.DO, "bank", cut_short)
    g = no_bank(world)
    with pytest.raises(type(cut)):
        start(g)
    assert chores.start_tries("Hero", cfg(bank=True), "bank") == tries


def test_what_walked_nowhere_is_not_one_of_the_tries(world: type[Game]) -> None:
    g = world({}, {}, arnebia=25000)        # 20000 is the reserve: no 20000 donation
    for _i in range(5):
        assert "reserve" in start(g, donation="20000")
    assert chores.start_tries("Hero", cfg(donation="20000"), "donation") == 0 and not g.talked


def test_a_secret_room_that_shared_is_no_failed_try(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    made = [0]

    def shared(b: Any, _cfg: dict[str, Any], practise: int = 0, share: bool = True) -> tuple[int, str]:
        made[0] += 1
        chores._note_share(chores.who(b), made[0], 1000.0 + 3600.0 * made[0])
        return made[0], "ocean shard"
    monkeypatch.setattr(chores, "share_visit", shared)
    g = world({}, {})
    for _i in range(4):
        assert "shared arnebia" in start(g, secret_room=True)
    assert chores.start_tries("Hero", cfg(secret_room=True), "secret_room") == 0 and made[0] == 4


def test_a_secret_room_waiting_for_the_half_hour_is_no_failed_try(world: type[Game]) -> None:
    g = world({}, {})
    g.clock.now = 10.0
    chores._note_share("Hero", 1, g.clock.time())
    for _i in range(4):
        assert "half hour" in start(g, secret_room=True)
    assert chores.start_tries("Hero", cfg(secret_room=True), "secret_room") == 0


def test_no_secret_room_entry_left_is_nothing_wrong(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(b: Any, *_a: object, **_k: object) -> tuple[int, str]:
        chores.put(chores.who(b), chores.NO_ENTRY_LEFT, True)
        raise Stopped("you can enter 0 more times")
    monkeypatch.setattr(chores, "share_visit", refused)
    g = world({}, {})
    assert "0 more times" in start(g, secret_room=True)
    assert g.chore_problems == []  # type: ignore[attr-defined]


@pytest.mark.parametrize("starting", [True, False])
def test_only_the_start_of_a_run_counts_tries(monkeypatch: pytest.MonkeyPatch, starting: bool) -> None:
    seen: list[dict[str, Any]] = []

    def ran(b: Any, _cfg: dict[str, Any], check_only: bool = False, only: Any = None, **kw: Any) -> list[Any]:
        seen.append(kw)
        return []
    monkeypatch.setattr(chores, "run", ran)
    b = SimpleNamespace(p={}, starting_up=starting)
    activities._chores(as_bot(b), False, {})
    activities._chores(as_bot(b), True, {})
    assert [kw["start"] for kw in seen] == [starting, False]


# ---------------------------------------------------------------------------------------- "Must succeed"
def must(monkeypatch: pytest.MonkeyPatch, g: Game, strict: bool = True, **over: Any) -> list[tuple[str, bool]]:
    """A Before farming list of one chores step, run on the pretend game."""
    def one(b: Any, _action: str) -> None:
        chores.run(b, cfg(**over))
    monkeypatch.setattr(triggers, "run_action", one)
    g.p["trigger_sequences"] = {"before": {"steps": [triggers.step("chores", deterministic=strict)]}}
    return triggers.run_stage(as_bot(g), "before", g.log, g.stop_event.is_set)


def test_a_must_succeed_chores_step_fails_on_a_menu_that_does_not_come(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    g = no_bank(world)
    with pytest.raises(triggers.TriggerFailed):
        must(monkeypatch, g, bank=True)
    assert any("something went wrong with: bank income" in line for line in g.lines)


def test_a_chores_step_that_need_not_succeed_goes_on(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    assert must(monkeypatch, no_bank(world), strict=False, bank=True) == [("chores", True)]


@pytest.mark.parametrize("over, arnebia", [({"donation": "20000"}, 25000), ({}, 100000)])
def test_nothing_to_do_does_not_fail_a_must_succeed_step(
        world: type[Game], monkeypatch: pytest.MonkeyPatch, over: dict[str, Any], arnebia: int) -> None:
    assert must(monkeypatch, world({}, {}, arnebia=arnebia), **over) == [("chores", True)]


def test_a_bank_that_says_nothing_does_not_fail_the_step(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    def silent(_g: Game) -> None:
        return None
    pages, _got = bank_pages()
    pages["bank"] = [("get deposit income", silent)]
    g = world(pages, {"bank": "bank"})
    assert must(monkeypatch, g, bank=True) == [("chores", True)]


def test_a_refusal_in_words_fails_the_step(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    def refuses(g: Game) -> None:
        g.say("you are not allowed here")
    rows: list[Entry] = [("get deposit income", refuses)]
    g = world({"bank": rows}, {"bank": "bank"})
    with pytest.raises(triggers.TriggerFailed):
        must(monkeypatch, g, bank=True)


# ---------------------------------------------------------------------------------------- the stop time
class Dated(Game):
    """The pretend game with a daily stop: check() ends the day's farming, as the bot's does."""
    daily_stop_at = 0.0
    daily_done = False

    def check(self) -> None:
        if self.daily_stop_at and not self.daily_done and self.clock.time() >= self.daily_stop_at:
            self.daily_done = True
            raise DayOver("the day's farming is over")

    def sleep(self, s: float) -> None:
        self.clock.now += s
        self.check()


def long_chores(monkeypatch: pytest.MonkeyPatch, minutes: int) -> list[str]:
    """Two chores, each taking that long."""
    done: list[str] = []

    def take(name: str) -> Callable[[Any, dict[str, Any], bool], tuple[str, bool]]:
        def chore(b: Any, _cfg: dict[str, Any], _check: bool) -> tuple[str, bool]:
            for _i in range(minutes):
                b.sleep(60)
            done.append(name)
            return "done", True
        return chore
    monkeypatch.setitem(chores.DO, "bank", take("bank"))
    monkeypatch.setitem(chores.DO, "feed", take("feed"))
    return done


def dated(world: type[Game], stop_in: float) -> Dated:
    g = Dated({}, {})
    g.daily_stop_at = g.clock.time() + stop_in
    return g


def test_the_chores_under_way_at_the_stop_time_finish_and_then_the_day_is_over(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    done = long_chores(monkeypatch, 10)
    g = dated(world, 5 * 60)
    stop = g.daily_stop_at
    with pytest.raises(DayOver):
        chores.run(as_bot(g), cfg(bank=True, feed=True))
    assert done == ["bank", "feed"] and g.daily_stop_at == stop and g.daily_done
    assert set(chores.done_today("Hero")) == {"bank", "feed"}


def test_chores_half_an_hour_past_the_stop_time_are_stopped_and_said(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    done = long_chores(monkeypatch, 25)
    g = dated(world, 60)
    stop = g.daily_stop_at
    with pytest.raises(DayOver):
        chores.run(as_bot(g), cfg(bank=True, feed=True))
    assert done == ["bank"] and g.daily_stop_at == stop
    assert any("30 minutes after the day's stop time" in line for line in g.lines)
    assert g.clock.time() <= stop + chorerules.LATE_MOST + 60


def test_chores_a_death_cut_go_on_past_the_stop_time(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    done = long_chores(monkeypatch, 10)
    bank = chores.DO["bank"]
    died: list[int] = []

    def die_once(b: Any, c: dict[str, Any], check: bool) -> tuple[str, bool]:
        if not died:
            died.append(1)
            b.clock.now += 10 * 60                  # the death comes after the stop time
            raise Respawned()
        return bank(b, c, check)
    monkeypatch.setitem(chores.DO, "bank", die_once)
    g = dated(world, 5 * 60)
    with pytest.raises(Respawned):
        chores.run(as_bot(g), cfg(bank=True, feed=True))
    with pytest.raises(DayOver):
        chores.run(as_bot(g), cfg(bank=True, feed=True))
    assert done == ["bank", "feed"]


def test_chores_done_before_the_stop_time_change_nothing(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    done = long_chores(monkeypatch, 1)
    g = dated(world, 3600)
    chores.run(as_bot(g), cfg(bank=True, feed=True))
    assert done == ["bank", "feed"] and not g.daily_done


def test_a_stop_time_already_passed_is_not_put_off(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    done = long_chores(monkeypatch, 1)
    g = dated(world, -1)
    with pytest.raises(DayOver):
        chores.run(as_bot(g), cfg(bank=True, feed=True))
    assert done == []


@pytest.mark.parametrize("before", [1, 10])              # the stop passes during the practice, or before it
def test_the_practice_in_the_secret_room_gets_no_time_past_the_stop(
        world: type[Game], monkeypatch: pytest.MonkeyPatch, before: int) -> None:
    long_chores(monkeypatch, before)
    practised: list[int] = []

    def visit(b: Any, _cfg: dict[str, Any], practise: int = 0, share: bool = True) -> tuple[int, str]:
        for _i in range(practise):
            b.sleep(60)
            practised.append(1)
        return 1, "ocean shard"
    monkeypatch.setattr(chores, "share_visit", visit)
    g = dated(world, 5 * 60)
    stop = g.daily_stop_at
    with pytest.raises(DayOver):
        chores.run(as_bot(g), cfg(bank=True, secret_room=True, practice_minutes=60))
    assert g.clock.time() <= max(stop, stop - 5 * 60 + before * 60) + 60 and len(practised) <= 5
    assert g.daily_stop_at == stop and not any("30 minutes after" in line for line in g.lines)


def test_sharing_without_practice_under_way_finishes_past_the_stop(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    shared: list[int] = []

    def visit(b: Any, _cfg: dict[str, Any], practise: int = 0, share: bool = True) -> tuple[int, str]:
        for _i in range(10):
            b.sleep(60)
        shared.append(practise)
        return 1, "ocean shard"
    monkeypatch.setattr(chores, "share_visit", visit)
    g = dated(world, 5 * 60)
    with pytest.raises(DayOver):
        chores.run(as_bot(g), cfg(secret_room=True))
    assert shared == [0]


def test_a_stop_time_already_spent_is_left_alone(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    done = long_chores(monkeypatch, 90)
    g = dated(world, 60)
    g.daily_done = True
    chores.run(as_bot(g), cfg(bank=True, feed=True))
    assert done == ["bank", "feed"]


# ---------------------------------------------------------------------------------------- refused at the start
FARM = "farm map=5121 minutes=1\n"
BOXED = {"vitals_key": "v", "points_key": "p", "mp_use": False,
         "chores": {"before_farming": True, "bank": True, "secret_room": True, "practice_minutes": 60}}


def refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, profile: dict[str, Any] | None = None,
            blocked: bool = True, **kw: Any) -> tuple[Run, list[Any], list[Any], list[tuple[str, bool]]]:
    """A plan about to be started (blocked: after the day's stop time): (the run, the links made,
    the chores runs asked for, the log)."""
    plan = (dt.datetime(2026, 1, 2, 4, 50), "05:00" if blocked else None)
    run, links, logs, _done = make(monkeypatch, tmp_path, text=FARM, plan=plan, runner=FarmingRunner, **kw)
    run.kind, run.profile = "plan", "Hero"
    monkeypatch.setattr(settings, "load_profile", stand_in(settings.load_profile, lambda character: dict(
        profile or BOXED)))
    monkeypatch.setattr(scan, "scan_and_save", stand_in(scan.scan_and_save, lambda link, character, game_folder="": (
        dict(profile or BOXED), {"class": "warrior"})))
    asked: list[Any] = []

    def chores_run(b: Any, key: str, check: bool = False, options: Any = None) -> None:
        asked.append((key, b.starting_up, dict(options or {})))
    monkeypatch.setattr(activities, "run", stand_in(activities.run, chores_run))
    return run, links, asked, logs


def test_a_start_after_the_stop_time_does_the_chores_then_is_refused(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, links, asked, logs = refused(monkeypatch, tmp_path)
    run.run()
    bot: Any = run.bot
    assert asked == [("chores", True, {"refused": True})] and not bot.ran and not bot.starting_up
    assert run.end_kind == "day_over" and not run.ended_by_itself and not run.failed and len(links) == 1
    assert bot.end_place == ("check",) and bot.finish_calls == 1 and bot.defend_calls == 1
    assert any("the day's farming is over" in line for line, _speak in logs)


def test_a_start_after_the_stop_time_knows_the_plan_s_next_level_stop(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, _links, _asked, _logs = refused(monkeypatch, tmp_path)
    run.text = "keep_level 50000\nkeep_drop 10\n" + FARM
    kept: list[tuple[object, object]] = []

    def chores_run(b: Any, key: str, check: bool = False, options: Any = None) -> None:
        kept.append((b.level_keep, b.drop_keep))       # what the secret room's assistant goes by
    monkeypatch.setattr(activities, "run", stand_in(activities.run, chores_run))
    run.run()
    assert kept == [(50000, 10)] and run.end_kind == "day_over"


def test_a_plan_that_can_t_be_read_is_refused_at_once_after_the_stop_time(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, _links, asked, _logs = refused(monkeypatch, tmp_path)
    run.text = "no such command\n"
    run.run()
    assert asked == [] and run.end_kind == "day_over"


@pytest.mark.parametrize("profile", [
    {"vitals_key": "v", "points_key": "p", "mp_use": False},                             # no chores at all
    {**BOXED, "chores": {"before_farming": False, "bank": True}},                        # not at a start
    {**BOXED, "chores": {"before_farming": True, "bank": False}},                        # nothing on
    {**BOXED, "chores": {"before_farming": True, "bank": False, "secret_room": False,    # only a practice
                         "room_use": "train", "practice_minutes": 60}},
])
def test_a_start_after_the_stop_time_with_no_chores_is_refused_at_once(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, profile: dict[str, Any]) -> None:
    run, links, asked, _logs = refused(monkeypatch, tmp_path, profile=profile)
    run.run()
    assert asked == [] and links == [] and run.end_kind == "day_over" and run.bot is None


def test_a_chores_step_of_the_before_list_counts_as_chores_at_the_start(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    listed = {**BOXED, "chores": {"bank": True},
              "trigger_sequences": {"before": {"steps": [triggers.step("chores")]}}}
    run, _links, asked, _logs = refused(monkeypatch, tmp_path, profile=listed)
    run.run()
    assert [key for key, _s, _o in asked] == ["chores"]


@pytest.mark.parametrize("how", ["tool", "errand", ""])
def test_only_a_plan_or_script_does_the_chores_when_refused(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, how: str) -> None:
    run, links, asked, _logs = refused(monkeypatch, tmp_path)
    run.kind = how
    run.run()
    assert asked == [] and links == []


def test_a_run_carried_on_after_the_stop_time_is_refused_as_before(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, links, asked, _logs = refused(monkeypatch, tmp_path)
    run.resume_row = {"text": "other", "path": []}
    run.run()
    assert asked == [] and links == []


def refusing(monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    """The bot's check `why` refuses the start, as the real one does."""
    def too_close(self: Any) -> None:
        stop = Stopped("not starting to farm")
        stop.stay, stop.chain_end = True, "done"
        if why == "drop_before_start":
            stop.drop_kept = True
        raise stop
    monkeypatch.setattr(FakeBot, why, too_close)


@pytest.mark.parametrize("why, options", [("level_before_start", {"refused": True}),
                                          ("drop_before_start", {"refused": True, "drop_kept": True})])
def test_a_start_refused_by_the_level_or_drop_time_does_the_chores_first(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, why: str, options: dict[str, bool]) -> None:
    refusing(monkeypatch, why)
    run, _links, asked, _logs = refused(monkeypatch, tmp_path, blocked=False)
    run.run()
    bot: Any = run.bot
    assert asked == [("chores", True, options)] and not bot.ran
    assert run.end_kind == "done" and not run.ended_by_itself and not bot.team_at_end


ONLY_THE_ROOM = {**BOXED, "chores": {"before_farming": True, "bank": False, "secret_room": True}}


@pytest.mark.parametrize("why, done", [("level_before_start", True), ("drop_before_start", False),
                                       ("stop time", True)])
def test_a_room_only_day_is_done_on_refusal_unless_the_drop_time_is_why(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, why: str, done: bool) -> None:
    if why != "stop time":
        refusing(monkeypatch, why)
    run, _links, asked, logs = refused(monkeypatch, tmp_path, profile=ONLY_THE_ROOM, blocked=why == "stop time")
    run.run()
    assert [key for key, _s, _o in asked] == (["chores"] if done else [])
    assert any("all the same" in line for line, _speak in logs) == done
    assert not cast("Any", run.bot).ran


def test_stop_during_the_chores_of_a_refused_start_ends_the_run(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, _links, _asked, _logs = refused(monkeypatch, tmp_path)

    def stop(b: Any, key: str, check: bool = False, options: Any = None) -> None:
        run.stop()
        raise Stopped("stopped by you", final=True)
    monkeypatch.setattr(activities, "run", stand_in(activities.run, stop))
    run.run()
    bot: Any = run.bot
    assert bot.finish_calls == 0 and run.end_kind != "day_over"


@pytest.mark.parametrize("cut", [Respawned(), DayOver("late")])
def test_deaths_or_the_stop_time_during_the_chores_still_end_refused(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, cut: Exception) -> None:
    run, _links, _asked, _logs = refused(monkeypatch, tmp_path)

    def cut_short(b: Any, key: str, check: bool = False, options: Any = None) -> None:
        raise cut
    monkeypatch.setattr(activities, "run", stand_in(activities.run, cut_short))
    run.run()
    assert run.end_kind == "day_over" and not run.ended_by_itself


def test_a_refused_run_practises_nothing_in_the_secret_room() -> None:
    assert chores.without_practice(cfg(secret_room=True, practice_minutes=60))["room_use"] == "share"
    only = chores.without_practice(cfg(room_use="train", practice_minutes=60))
    assert chores.room_use(only) == "off" and not chores.wanted(only, "secret_room")
    same = cfg(secret_room=True)
    assert chores.without_practice(same) is same


def test_the_chores_say_when_the_practice_is_left_out(world: type[Game]) -> None:
    g = world({}, {})
    assert chores.run(as_bot(g), cfg(room_use="train", practice_minutes=60), refused=True) == []
    assert any("no practice in a run that isn't farming" in line for line in g.lines)


@pytest.mark.parametrize("near", [True, False])
def test_a_refused_run_stays_out_of_the_secret_room_near_the_next_level(
        world: type[Game], monkeypatch: pytest.MonkeyPatch, near: bool) -> None:
    visits: list[int] = []

    def visit(_b: Any, _cfg: dict[str, Any], practise: int = 0, share: bool = True) -> tuple[int, str]:
        visits.append(practise)
        return 1, "ocean shard"
    monkeypatch.setattr(chores, "share_visit", visit)
    monkeypatch.setattr(chores.secretroom, "level_near", returning(5000 if near else None))
    g = world({}, {})
    chores.run(as_bot(g), cfg(secret_room=True, practice_minutes=60), refused=True)
    assert visits == ([] if near else [0])
    assert any("the next level is near" in line for line in g.lines) == near


@pytest.mark.parametrize("over", [{"secret_room": True}, {"secret_room": True, "practice_minutes": 60},
                                  {"room_use": "train", "practice_minutes": 60}])
def test_refused_for_the_drop_time_kept_nothing_goes_into_the_secret_room(
        world: type[Game], monkeypatch: pytest.MonkeyPatch, over: dict[str, Any]) -> None:
    monkeypatch.setattr(chores, "share_visit", failing("into the secret room"))
    monkeypatch.setattr(chores.secretroom, "level_near", failing("the drop time already says no"))
    g = world({}, {})
    assert chores.run(as_bot(g), cfg(**over), refused=True, drop_kept=True) == []
    assert [line for line in g.lines if "secret room" in line] == [
        "secret room: left out, your drop time is down to what you save and the room spends it"]


def test_refused_for_the_drop_time_with_the_room_off_says_nothing_of_it(world: type[Game]) -> None:
    g = world({}, {})
    chores.run(as_bot(g), cfg(), refused=True, drop_kept=True)
    assert not any("secret room" in line for line in g.lines)


def test_the_chores_job_passes_the_drop_time_refusal_on(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[bool, bool]] = []

    def ran(b: Any, _cfg: dict[str, Any], check_only: bool = False, only: Any = None, start: bool = False,
            refused: bool = False, drop_kept: bool = False) -> list[Any]:
        seen.append((refused, drop_kept))
        return []
    monkeypatch.setattr(chores, "run", ran)
    b = SimpleNamespace(p={}, starting_up=True)
    activities._chores(as_bot(b), False, {"refused": True, "drop_kept": True})
    activities._chores(as_bot(b), False, {"refused": True})
    assert seen == [(True, True), (True, False)]


@pytest.mark.parametrize("how, tool", [("errand", True), ("tool", True), ("plan", False), ("script", False)])
def test_a_run_knows_whether_it_is_a_tools_job(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, how: str, tool: bool) -> None:
    run, _links, _logs, _done = make(monkeypatch, tmp_path)
    run.kind = how
    run.run()
    bot: Any = run.bot
    assert bot.tool_run is tool


# ---------------------------------------------------------------------------------------- the script line
@pytest.mark.parametrize("line", ["chores only=", "chores only= bank", "chores only=,", "chores check only=",
                                  "chores only=bank only="])
def test_an_only_that_names_no_chore_is_refused(line: str) -> None:
    with pytest.raises(script.ScriptError, match="only="):
        script.parse(line + "\n")


@pytest.mark.parametrize("line, only", [("chores", []), ("chores only=bank", ["bank"]),
                                        ("chores check only=bank,feed,", ["bank", "feed"])])
def test_the_chores_line_as_before(line: str, only: list[str]) -> None:
    main, _subs, _on_stop = script.parse(line + "\n")
    assert main[0].opts["only"] == only
