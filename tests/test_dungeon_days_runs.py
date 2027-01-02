"""The day's limits and dungeons (asked 2027-01-02): a run with dungeons in it isn't refused, or ended, for the
drop time or for the daily stop before the reset - its public farming is skipped and its dungeons are still done."""
from __future__ import annotations

import datetime as dt
import threading
from pathlib import Path
from typing import Any, cast

import pytest

import simgame
from conftest import Clock, as_bot, stand_in
from test_day_stop_kept import day_stop_in, said_by
from test_runner import FakeBot, make
from unclefarmer import atlas, daily
from unclefarmer.engine import activities, autopilot, chores, dungeon, dungeonday, resume, script, triggers
from unclefarmer.engine.botparts.base import DayOver, DropSpent, Stopped
from unclefarmer.engine.botparts.farming import FarmingMixin
from unclefarmer.engine.runner import Run
from unclefarmer.gui.mainparts import carryon

SURE = 1503          # Spider cave, a dungeon
LISTED = 1745        # another confirmed one
FIELD = 5281         # Margit Rainforest
CITY = 5121          # Tulip City
SKIPPED = "the dungeons are still done"


def quiet(*_a: Any) -> None:
    pass


def made(text: str = "x") -> Run:
    return Run(text, "Hero", 1, on_log=quiet, on_done=quiet)


class Wire:
    def json(self, line: str) -> dict[str, Any]:
        return {}


class Game:
    """The bot a script drives: farm() notes what was farmed and whether the daily stop was held off."""

    def __init__(self, *, dungeons: bool = True) -> None:
        self.p: dict[str, Any] = {"stop_on_drop_time": True}
        self.clock = Clock()
        self.stop_event = threading.Event()
        self.dungeons_too = dungeons
        self.public_off = ""
        self.public_said = False
        self.daily_stop_at = 0.0
        self.daily_done = dungeons
        self.daily_reset = "05:00"
        self.day_pending = False
        self.drop_keep: int | None = None
        self.watches: list[Any] = []
        self.farmed = False
        self.kills = 0
        self.tally = None
        self.a = Wire()
        self.here = FIELD
        self.spare = 100.0                      # seconds of drop time still to farm
        self.cuts: dict[int, Stopped] = {}     # map -> what its next farm is cut by
        self.farms: list[tuple[int, bool]] = []    # (map, was the daily stop armed)
        self.lines: list[str] = []
        self.spoken: list[str] = []
        self.left = 0
        self.drop_free = False                  # farming a confirmed dungeon

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)
        if speak:
            self.spoken.append(line)

    def day_gate(self) -> None:
        pass

    def me(self) -> dict[str, Any]:
        return {"hp": 1, "maxhp": 1, "x": 10.0, "y": 10.0}

    def level_before_start(self) -> None:
        pass

    def mp_now(self, me: dict[str, Any], now: float) -> None:
        return None

    def own_hp_share(self, me: dict[str, Any]) -> float:
        return 100.0

    def minutes(self) -> float:
        return 0.0

    def snap(self) -> dict[str, Any]:
        return {"self": self.me()}

    def check(self) -> None:
        assert len(self.farms) < 20 and len(self.lines) < 200, "the loop never ends"

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)

    def map_id(self) -> int:
        return self.here

    def refresh_sheet(self, force: bool = False) -> dict[str, Any]:
        return {}

    def drop_to_farm(self, sheet: dict[str, Any]) -> tuple[float, float]:
        return 3600.0, self.spare

    def leave_monsters(self) -> None:
        self.left += 1

    def farm(self, mid: int, **_kw: Any) -> None:
        self.farms.append((mid, not self.daily_done))
        cut = self.cuts.pop(mid, None)
        if cut is not None:
            self.daily_done = True
            raise cut


@pytest.fixture(autouse=True)
def no_zones(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dungeonday.hazards, "require_out", stand_in(dungeonday.hazards.require_out, lambda bot: None))
    monkeypatch.setattr(dungeonday.poisonmap, "out_after_run",
                        stand_in(dungeonday.poisonmap.out_after_run, lambda bot: None))


def play(g: Game, text: str) -> None:
    script.Runner(as_bot(g), text).run()


def maps(g: Game) -> list[int]:
    return [mid for mid, _armed in g.farms]


MIXED = "farm map=%d\nfarm map=%d minutes=15\nfarm map=%d\n" % (FIELD, SURE, FIELD)


@pytest.mark.parametrize("cut, off", [(DayOver("over"), "day"), (DropSpent("drop"), "drop")])
def test_a_public_farm_cut_by_the_day_leaves_the_dungeon_to_do(cut: Stopped, off: str) -> None:
    g = Game()
    g.cuts[FIELD] = cut
    play(g, MIXED)
    assert g.farms == [(FIELD, True), (SURE, False)]      # armed on the field only; no second field farm
    assert g.left == 1 and g.public_off == off and not g.day_pending
    assert len([line for line in g.spoken if SKIPPED in line]) == 1


def test_the_drop_time_used_up_meanwhile_skips_the_farm_without_setting_out() -> None:
    g = Game()
    g.spare = -1.0
    play(g, MIXED)
    assert maps(g) == [SURE] and g.public_off == "drop" and g.left == 0


def test_a_stop_passed_during_a_dungeon_skips_the_farm_after_it() -> None:
    g = Game()
    g.daily_stop_at = g.clock.time() - 1
    play(g, MIXED)
    assert maps(g) == [SURE] and g.public_off == "day"


def test_no_drop_stop_asked_skips_nothing() -> None:
    g = Game()
    g.p, g.spare = {"stop_on_drop_time": False}, -1.0
    play(g, MIXED)
    assert maps(g) == [FIELD, SURE, FIELD]


def test_without_dungeons_the_day_ends_the_script_as_before() -> None:
    g = Game(dungeons=False)
    g.cuts[FIELD] = DayOver("over")
    with pytest.raises(DayOver):
        play(g, MIXED)
    assert maps(g) == [FIELD] and g.left == 0


@pytest.mark.parametrize("text, done", [
    ("repeat\n  farm map=%d minutes=1\n  farm map=%d minutes=1\nend\n" % (FIELD, SURE), [SURE]),
    ("repeat\n  farm map=%d\nend\nfarm map=%d\n" % (FIELD, SURE), [SURE]),
    ("repeat\n  if kills > 5\n    farm map=%d\n  end\nend\nfarm map=%d\n" % (FIELD, SURE), [SURE]),
    ("while kills < 5\n  call round\nend\nsub round\n  farm map=%d\n  farm map=%d\nend\n" % (FIELD, SURE), [SURE]),
])
def test_a_loop_of_public_farming_has_its_last_turn(text: str, done: list[int]) -> None:
    g = Game()
    g.public_off, g.public_said = "day", True
    play(g, text)
    assert maps(g) == done


def test_a_loop_goes_on_while_public_farming_may() -> None:
    g = Game()
    play(g, "repeat 3\n  farm map=%d\nend\n" % FIELD)
    assert maps(g) == [FIELD] * 3


def test_a_follow_is_held_to_the_day_as_before() -> None:
    g = Game()
    g.public_off = "day"
    with pytest.raises(DayOver):
        play(g, "farm map=%d\nfollow Bob\n" % SURE)
    assert maps(g) == [SURE]


def test_on_stop_keeps_its_dungeon_and_skips_its_farm() -> None:
    g = Game()
    g.public_off = "drop"
    play(g, "say hi\non_stop\n  farm map=%d\n  farm map=%d\nend\n" % (FIELD, SURE))
    assert maps(g) == [SURE]


# ---------------------------------------------------------------------------------------- what a run has to do
def work(text: str, here: int | None = None, maybe: bool = False, p: dict[str, Any] | None = None,
         stages: tuple[str, ...] = ()) -> tuple[bool, bool]:
    main, subs, on_stop = script.parse(text)
    return dungeonday.work(main + on_stop, subs, p or {}, stages, here, maybe)


def test_what_counts_as_a_dungeon_to_do() -> None:
    assert work("dungeon\n") == (True, False)
    assert work("dungeon check\n") == (False, False)
    assert work("farm map=%d\nfarm map=%d\n" % (FIELD, SURE)) == (True, True)
    assert work("farm\n") == (False, True) and work("farm\n", here=FIELD) == (False, True)
    assert work("farm\n", here=SURE) == (True, True) and work("farm\n", maybe=True) == (True, True)
    assert work("say hi\n") == (False, False)


def test_the_lists_count_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before: dict[str, Any] = {"trigger_sequences": {"before": {"steps": [triggers.step("dungeon")]},
                                    "after": {"steps": [triggers.step("sell_shards")]}}}
    assert work("farm map=%d\n" % FIELD, p=before, stages=("before", "after")) == (True, True)
    assert work("farm map=%d\n" % FIELD, p=before, stages=("after",)) == (False, True)

    run = made("farm map=%d\n" % FIELD)
    run.kind = "script"
    assert run._dungeon_work(before) == (True, True)           # pyright: ignore[reportPrivateUsage]
    run.resume_row = {"before_done": True, "text": resume.fingerprint(run.text)}
    assert run._dungeon_work(before) == (False, True)          # pyright: ignore[reportPrivateUsage]
    run.resume_row = None
    run.text = "triggers off\nfarm map=%d\n" % FIELD
    assert run._dungeon_work(before) == (False, True)          # pyright: ignore[reportPrivateUsage]
    run.kind, run.text = "trigger", "before"
    assert run._dungeon_work(before) == (True, False)          # pyright: ignore[reportPrivateUsage]


# ---------------------------------------------------------------------------------------- the start of a run
class Mixed(FakeBot):
    public_off = ""
    public_said = False
    dungeons_too = False
    daily_done = False
    daily_stop_at = 0.0


def started(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str, blocked: bool,
            snap: dict[str, Any] | None = None) -> tuple[Run, list[Any], list[tuple[str, bool]]]:
    plan = (dt.datetime(2099, 1, 2, 4, 50), "05:00" if blocked else None)
    run, links, logs, _done = make(monkeypatch, tmp_path, text=text, plan=plan, snap=snap)
    run.kind, run.profile = "plan", "Hero"
    from unclefarmer.engine import runner
    monkeypatch.setattr(runner, "Bot", Mixed)
    for name in ("_keep_place", "save_place"):               # (the pretend script has no place to keep)
        monkeypatch.setattr(run, name, quiet)
    run.run()
    return run, links, logs


def test_a_start_after_the_stop_time_does_the_dungeons(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, _links, logs = started(monkeypatch, tmp_path, "farm map=%d\ndungeon\n" % FIELD, blocked=True)
    bot: Any = run.bot
    assert bot.ran and bot.dungeons_too and bot.public_off == "day" and bot.daily_done and not bot.daily_stop_at
    assert any(SKIPPED in line and speak for line, speak in logs) and not run.failed


def test_a_start_before_the_stop_time_holds_the_public_farming_to_it(monkeypatch: pytest.MonkeyPatch,
                                                                     tmp_path: Path) -> None:
    run, _links, logs = started(monkeypatch, tmp_path, "farm map=%d\ndungeon\n" % FIELD, blocked=False)
    bot: Any = run.bot
    assert bot.ran and bot.dungeons_too and not bot.public_off and bot.daily_done and bot.daily_stop_at
    assert not any(SKIPPED in line for line, _speak in logs)


@pytest.mark.parametrize("text, joined", [("farm map=%d\n" % FIELD, False), ("farm\n", True)])
def test_a_start_after_the_stop_time_without_dungeons_is_refused_as_before(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str, joined: bool) -> None:
    run, links, _logs = started(monkeypatch, tmp_path, text, blocked=True)
    assert run.bot is None and run.end_kind == "day_over" and bool(links) == joined


def test_a_farm_without_a_map_started_in_a_dungeon_is_not_refused(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    inside = {"ok": True, "self": {"name": "Hero", "id": 7, "x": 5, "y": 6}, "map": {"id": SURE}}
    run, _links, _logs = started(monkeypatch, tmp_path, "farm\n", blocked=True, snap=inside)
    bot: Any = run.bot
    assert bot is not None and bot.ran and not run.failed and run.end_kind != "day_over"


def test_the_drop_time_used_up_at_the_start_is_no_refusal_with_dungeons() -> None:
    g = Game()
    g.spare = -1.0
    Run._level_first(as_bot(g), [], True)          # pyright: ignore[reportPrivateUsage]
    assert g.public_off == "drop" and any(SKIPPED in line for line in g.spoken)


def test_public_farming_skipped_still_has_its_after_farming_list() -> None:
    run = made("")
    g = Game()
    run.bot, run.kind = as_bot(g), "plan"
    assert not run._farming_ended()                # pyright: ignore[reportPrivateUsage]
    g.public_off = "day"
    assert run._farming_ended()                    # pyright: ignore[reportPrivateUsage]
    run.kind = "tool"
    assert not run._farming_ended()                # pyright: ignore[reportPrivateUsage]


def test_the_run_carried_on_and_its_chain_row_know_the_day() -> None:
    run = made()
    g = Game()
    g.public_off, run.bot, run.kind, run.in_chain, run.ended_by_itself = "day", as_bot(g), "plan", True, True
    g.farmed = True
    where: dict[str, Any] = {"path": []}
    assert run._row_of(where, False)["public_off"] == "day"      # pyright: ignore[reportPrivateUsage]
    assert run._drop_spare() is None                             # pyright: ignore[reportPrivateUsage]
    again = Game()
    run.bot = as_bot(again)
    run._take_public_off({"public_off": "day"})                  # pyright: ignore[reportPrivateUsage]
    assert again.public_off == "day" and again.spoken
    alone = Game(dungeons=False)                                 # its dungeon was done before the interruption
    run.bot = as_bot(alone)
    run._take_public_off({"public_off": "drop"})                 # pyright: ignore[reportPrivateUsage]
    assert alone.public_off == "drop" and alone.dungeons_too and alone.daily_done
    plain = Game(dungeons=False)
    run.bot = as_bot(plain)
    run._take_public_off({"path": []})                           # pyright: ignore[reportPrivateUsage]
    assert not plain.public_off and not plain.dungeons_too


@pytest.mark.parametrize("day, kind", [("2000-01-01", "day_over"), (None, "")])
def test_a_chain_farms_nothing_more_once_its_row_s_dungeons_crossed_the_reset(
        monkeypatch: pytest.MonkeyPatch, day: str | None, kind: str) -> None:
    run = made()
    g = Game()
    g.public_off, run.ended_by_itself, run.public_day = "day", True, day or daily.game_day()
    run.bot = as_bot(g)
    for name in ("_after_farming", "_talents_back", "_medals_back", "_paused_game_lost"):
        monkeypatch.setattr(run, name, quiet)
    run._closing()                                 # pyright: ignore[reportPrivateUsage]
    assert run.end_kind == kind


# ---------------------------------------------------------------------------------------- the lists and chores
def test_a_list_step_of_public_farming_alone_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    g = Game()
    g.public_off = "day"
    ran: list[str] = []
    monkeypatch.setattr(triggers, "run_action",
                        stand_in(triggers.run_action, lambda b, action: ran.append(action)))
    monkeypatch.setattr(triggers, "step_farms", stand_in(triggers.step_farms, lambda b, action: True))
    monkeypatch.setattr(dungeonday, "step_work",
                        stand_in(dungeonday.step_work, lambda p, action, here=None, maybe=False: (action == "both", True)))
    for action in ("public", "both"):
        triggers.run_step(as_bot(g), action, quiet, g.log)
    assert ran == ["both"] and any("skipped" in line for line in g.lines)


@pytest.mark.parametrize("off, room", [("day", "share"), ("drop", "off")])
def test_the_chores_keep_off_the_secret_room_s_practice(monkeypatch: pytest.MonkeyPatch, off: str, room: str) -> None:
    g = Game()
    g.public_off = off
    seen: list[dict[str, Any]] = []
    def noted(_b: Any, cfg: dict[str, Any], *_a: Any) -> None:
        seen.append(cfg)
    monkeypatch.setattr(chores, "_run", noted)
    monkeypatch.setattr(chores.secretroom, "level_near",
                        stand_in(chores.secretroom.level_near, lambda b, force=False: None))
    chores.run(as_bot(g), dict(chores.DEFAULTS, secret_room=True, room_use="train_share", practice_minutes=60))
    assert chores.room_use(seen[0]) == room


def test_the_stop_during_the_chores_ends_only_the_chores_in_a_run_with_dungeons(
        monkeypatch: pytest.MonkeyPatch) -> None:
    def over(*_a: Any) -> None:
        raise DayOver("over")
    monkeypatch.setattr(chores, "_run", over)
    g = Game()
    chores.run(as_bot(g), dict(chores.DEFAULTS))
    assert g.public_off == "day" and g.daily_done
    with pytest.raises(DayOver):
        chores.run(as_bot(Game(dungeons=False)), dict(chores.DEFAULTS))


# ---------------------------------------------------------------------------------------- in the pretend game
def test_the_stop_in_the_middle_of_a_farm_leaves_the_dungeon_to_do(
        sim_env: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    game: simgame.SimGame = sim_env()
    stop = day_stop_in(monkeypatch, game, 90)
    visits: list[float] = []

    def visit(b: Any, cfg: dict[str, Any], check_only: bool = False, cave: str | None = None) -> list[str]:
        b.check()                       # the daily stop is held off for the dungeon
        visits.append(game.clock.time())
        return ["visited"]
    monkeypatch.setattr(dungeon, "run", visit)
    monkeypatch.setattr(dungeonday, "leave_farm", stand_in(dungeonday.leave_farm, lambda b: None))
    s = simgame.Soak(game, "end_at here\nfarm minutes=10\ndungeon\nfarm minutes=10\nsay all done", watchdog=120)
    every = said_by(s)
    s.go()
    assert len(visits) == 1 and stop <= visits[0] < stop + 300, every[-20:]
    assert any("all done" in line for line in every) and any(SKIPPED in line for line in every), every[-20:]
    assert s.run.ended_by_itself and not s.run.failed, s.reason
    assert cast("Any", activities.BY_KEY["dungeon"]).farms


# ---------------------------------------------------------------------------------------- out of potions
@pytest.mark.parametrize("cut", [DayOver("over"), DropSpent("drop")])
def test_the_day_that_takes_a_potion_stop_s_place_ends_the_script(cut: Stopped) -> None:
    g = Game()
    g.cuts[FIELD] = cut                  # the practice after the potion stop, cut by the day's limit
    g.__dict__["_potions_stopped"] = True
    with pytest.raises(type(cut)):
        play(g, MIXED)
    assert maps(g) == [FIELD] and not g.public_off      # never on to the dungeon with no potions


@pytest.mark.parametrize("dungeons, armed", [(True, True), (False, False)])
def test_practice_after_a_dungeon_s_farm_is_held_to_the_daily_stop(dungeons: bool, armed: bool) -> None:
    g = Game(dungeons=dungeons)
    g.daily_done, g.daily_stop_at = dungeons, g.clock.time() + 600
    seen: list[bool] = []

    def practise(kind: str) -> None:
        seen.append(not g.daily_done)
    g.__dict__["_practise_instead"] = practise
    gone = Stopped("out of red potions - stopping", final=True)
    gone.practise = "hp"
    with pytest.raises(Stopped) as raised:
        FarmingMixin._farm_over(as_bot(g), SURE, gone)        # pyright: ignore[reportPrivateUsage]
    assert raised.value is gone and seen == [armed or not dungeons]
    assert g.daily_done == dungeons                          # put back as it was


# ---------------------------------------------------------------------------------------- the secret room
ROOM = next(int(m) for m in atlas.maps() if atlas.kind(int(m)) == "secret_room")


def in_the_room(g: Game) -> list[str]:
    out: list[str] = []

    def leave_instance() -> bool:
        out.append("left")
        g.here = CITY
        return True
    g.here = ROOM
    g.__dict__.update(leave_instance=leave_instance, close_dialogs=lambda: None)
    return out


def test_a_cut_farm_leaves_the_secret_room_it_was_in() -> None:
    g = Game()
    out = in_the_room(g)
    dungeonday.leave_farm(as_bot(g))
    assert out == ["left"] and g.left == 1


def test_the_stop_during_the_chores_leaves_the_secret_room(monkeypatch: pytest.MonkeyPatch) -> None:
    def over(*_a: Any) -> None:
        raise DayOver("over")
    monkeypatch.setattr(chores, "_run", over)
    g = Game()
    out = in_the_room(g)
    chores.run(as_bot(g), dict(chores.DEFAULTS))
    assert out == ["left"] and g.public_off == "day"


def test_a_stop_raised_under_the_arming_is_spent() -> None:
    g = Game()
    g.drop_free = True
    with dungeonday.armed(as_bot(g)):
        assert not g.daily_done and not g.drop_free          # the room is held, also from a dungeon's farm
    assert g.daily_done and g.drop_free
    g.daily_done = False                                     # (armed already: an outer one)
    with pytest.raises(DayOver), dungeonday.armed(as_bot(g)):
        raise DayOver("over")
    assert g.daily_done


@pytest.mark.parametrize("dungeon_farm", [True, False])
def test_the_stop_during_a_share_trip(monkeypatch: pytest.MonkeyPatch, dungeon_farm: bool) -> None:
    g = Game()
    g.drop_free, g.daily_stop_at = dungeon_farm, g.clock.time() + 600
    trips: list[int] = []
    seen: list[tuple[bool, bool]] = []

    def visit(b: Any, cfg: dict[str, Any], practise: int = 0, back_to: Any = None,
              share: bool = True) -> tuple[int, str]:
        seen.append((g.daily_done, g.drop_free))
        raise DayOver("over")
    monkeypatch.setattr(chores, "trip_due", stand_in(chores.trip_due, lambda b: True))
    monkeypatch.setattr(chores, "share_visit", stand_in(chores.share_visit, visit))
    monkeypatch.setattr(chores, "shares", stand_in(chores.shares, lambda name: (0, set[int]())))
    monkeypatch.setattr(chores, "trip_over", stand_in(chores.trip_over, lambda b, used_before: None))
    monkeypatch.setattr(chores, "who", stand_in(chores.who, lambda b: "Hero"))
    g.__dict__.update(travel=trips.append, set_modes=lambda: None)
    if dungeon_farm:                     # the visit ends there, the dungeon's farm goes on
        assert FarmingMixin.share_trip(as_bot(g), SURE) is True
        assert trips == [SURE] and g.public_off == "day" and g.daily_done and g.drop_free
    else:                                # a public farm is cut whole, by its line
        with pytest.raises(DayOver):
            FarmingMixin.share_trip(as_bot(g), FIELD)
        assert not trips
    assert seen == [(False, False)]


@pytest.mark.parametrize("blocked", [False, True])
def test_a_run_that_farms_only_dungeons_still_holds_the_secret_room(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, blocked: bool) -> None:
    run, _links, logs = started(monkeypatch, tmp_path, "farm map=%d\n" % SURE, blocked=blocked)
    bot: Any = run.bot
    assert bot.ran and bot.dungeons_too and bot.daily_done and bot.public_said and not run.failed
    assert bot.public_off == ("day" if blocked else "") and bool(bot.daily_stop_at) != blocked
    assert not any(SKIPPED in line or "farming stops at" in line for line, _speak in logs)


def test_a_dungeon_command_alone_is_held_to_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, _links, _logs = started(monkeypatch, tmp_path, "dungeon\n", blocked=True)
    bot: Any = run.bot
    assert bot.ran and not bot.dungeons_too and not bot.daily_stop_at


# ---------------------------------------------------------------------------------------- across the reset
def test_a_loop_whose_farm_is_not_reached_still_ends_at_the_stop() -> None:
    g = Game()
    g.daily_stop_at = g.clock.time() - 1
    play(g, "repeat\n  if kills > 5\n    farm map=%d\n  end\n  say round\nend\nfarm map=%d\n" % (FIELD, SURE))
    assert maps(g) == [SURE] and g.public_off == "day"


@pytest.mark.parametrize("off, safety, kind", [("", False, "day_over"), ("drop", False, "day_over"),
                                               ("day", False, "day_over"), ("", True, "")])
def test_dungeons_that_took_the_run_past_the_reset_end_its_day(off: str, safety: bool, kind: str) -> None:
    run = made()
    g = Game()
    g.public_off, run.ended_by_itself, run.public_day, run.safety_stop = off, True, "2000-01-01", safety
    run.bot, run.in_chain, g.farmed = as_bot(g), True, True
    run._note_the_reset()                          # pyright: ignore[reportPrivateUsage]
    assert run.crossed_reset and run.end_kind == kind      # a safety stop keeps its alarm
    assert run._drop_spare() is None                       # pyright: ignore[reportPrivateUsage]


def test_the_place_keeps_the_day_the_run_started_on() -> None:
    run = made()
    g = Game()
    run.bot, run.kind, run.public_day = as_bot(g), "plan", daily.game_day()
    row = run._row_of({"path": []}, False)         # pyright: ignore[reportPrivateUsage]
    assert row["public_day"] == daily.game_day() and "public_off" not in row
    run._take_public_off(row)                      # pyright: ignore[reportPrivateUsage]
    assert not g.public_off
    # carried on after the reset passed during its dungeons: nothing of it farms on the new day
    again = Game()
    run.bot = as_bot(again)
    run._take_public_off(dict(row, public_day="2000-01-01"))      # pyright: ignore[reportPrivateUsage]
    assert again.public_off == "day" and again.spoken and run.public_day == "2000-01-01"
    assert run.day_marks() == {"public_off": "day", "public_day": "2000-01-01"}
    run.bot = as_bot(Game(dungeons=False))         # any other run keeps none of it
    assert run.day_marks() == {}


def test_a_run_lost_before_its_first_save_keeps_its_day(monkeypatch: pytest.MonkeyPatch) -> None:
    run = made()
    g = Game()
    g.public_off, run.bot, run.public_day = "drop", as_bot(g), "2000-01-01"
    monkeypatch.setattr(resume, "get", stand_in(resume.get, lambda key: None))
    row = carryon._row_of(run, "Hero", ("plan", "x"))       # pyright: ignore[reportPrivateUsage]
    assert row["public_off"] == "drop" and row["public_day"] == "2000-01-01"


# ---------------------------------------------------------------------------------------- on_stop and Autopilot
@pytest.mark.parametrize("flag, done", [("stay", []), ("asked", []), ("plan_rule", [SURE])])
def test_on_stop_goes_into_no_dungeon_when_the_player_has_the_character(flag: str, done: list[int]) -> None:
    g = Game()
    stop = Stopped("take over", final=True)
    setattr(stop, flag, True)
    g.cuts[FIELD] = stop
    text = "farm map=%d\non_stop\n  farm map=%d\n  say after\n" % (FIELD, SURE)
    if not done:
        text += "  dungeon\n  call more\n"
    with pytest.raises(Stopped):
        play(g, text + "end\nsub more\n  farm map=%d\nend\n" % LISTED)
    assert maps(g)[1:] == done and any(line == "after" for line in g.lines)


def test_the_day_script_keeps_the_plan_s_end_place_over_the_dungeon_s() -> None:
    p: dict[str, Any] = {"trigger_sequences": {"before": {"steps": []},
                                               "after": {"steps": [triggers.step("dungeon")]}}}
    text = autopilot.day_script(p, "end_at hearthstone\nfarm map=%d\n" % FIELD,
                                lambda a: autopilot.step_text(p, a), "the day of Hero")
    main, _subs, on_stop = script.parse(text)
    assert [n.kind for n in on_stop] == ["dungeon"]
    assert [n.opts["end"] for n in main if n.kind == "end_at"] == [("hearthstone",)]
