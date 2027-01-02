"""The script command restart_game: the run ends to be started again in a game opened anew, at most
so many times a game day per character; where it can't, the line is passed over and the script goes on."""
from __future__ import annotations

import types
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

import simgame
from conftest import as_bot, returning
from test_script import FakeBot
from unclefarmer import daily, gameinstall, jsonio, paths, settings
from unclefarmer.engine import resume, script as S
from unclefarmer.engine.botparts.base import RestartGame
from unclefarmer.engine.runner import Run
from unclefarmer.gui import agentfix
from unclefarmer.gui.mainparts import alerts, carryon as carry_part, runs as runs_part

HERO = settings.character_profile("Hero", 1, "S1")


class Bot(FakeBot):
    def __init__(self, attacking: set[int] | None = None, map_id: int = 5121) -> None:
        super().__init__()
        self.attacking = attacking or set()
        self.map = map_id

    def fresh_attackers(self) -> set[int]:
        return self.attacking

    def map_id(self) -> int:
        return self.map


def runner(bot: Bot, text: str, answer: str = "", main: bool = True) -> tuple[S.Runner, list[int]]:
    """A script whose run answers restart_game with *answer* ("": go ahead); the max asked for."""
    asked: list[int] = []
    r = S.Runner(as_bot(bot), text)
    r.main_run = main

    def hook(most: int) -> str:
        asked.append(most)
        return answer
    r.restart_hook = hook
    return r, asked


def refusals(bot: Bot) -> list[str]:
    return [line for line, _speak in bot.logs if "the game isn't restarted" in line]


# ---------------------------------------------------------------- the line
@pytest.mark.parametrize(("line", "most"), [("restart_game", 3), ("restart_game max=1", 1),
                                            ("restart_game max = 5", 5), ("RESTART_GAME max=2", 2)])
def test_how_many_restarts_the_line_allows(line: str, most: int) -> None:
    main, _subs, _on_stop = S.parse(line)
    assert main[0].opts["max"] == most


@pytest.mark.parametrize("line", ["restart_game max=0", "restart_game max=6", "restart_game now", "restart_game 2",
                                  "restart_game max=two", "restart_game max="])
def test_a_line_that_says_something_else_is_refused_by_the_check(line: str) -> None:
    assert "restart_game" in (S.check(line) or "")


def test_going_ahead_ends_the_script_without_on_stop() -> None:
    bot = Bot()
    r, asked = runner(bot, 'say before\nrestart_game max=2\nsay after\non_stop\n  say tidy\nend')
    with pytest.raises(RestartGame):
        r.run()
    said = [line for line, _speak in bot.logs]
    assert asked == [2] and "before" in said and "after" not in said and "tidy" not in said
    assert r.ending is None


def test_a_refusal_is_said_once_and_the_script_goes_on() -> None:
    bot = Bot()
    r, asked = runner(bot, "repeat 3\n  restart_game\nend\nsay after", answer="the limit of 3 for today is reached")
    r.run()
    assert asked == [3, 3, 3] and len(refusals(bot)) == 1 and "after" in [line for line, _s in bot.logs]
    assert "line 2: the game isn't restarted: the limit of 3 for today is reached" in refusals(bot)[0]


@pytest.mark.parametrize(("bot", "main", "why"), [
    (Bot(attacking={9}), True, "something is attacking"),
    (Bot(map_id=1792), True, "dungeon"),                 # White Bone Cave
    (Bot(), False, "Before or After"),
])
def test_where_it_cannot_happen_it_is_not_even_asked(bot: Bot, main: bool, why: str) -> None:
    r, asked = runner(bot, "restart_game\nsay after", main=main)
    r.run()
    assert asked == [] and why in refusals(bot)[0] and "after" in [line for line, _s in bot.logs]


def test_not_from_on_stop() -> None:
    bot = Bot()
    r, asked = runner(bot, "say main\non_stop\n  restart_game\n  say tidy\nend")
    r.run()
    assert asked == [] and "not from on_stop" in refusals(bot)[0]
    assert "tidy" in [line for line, _s in bot.logs]


def test_a_script_run_by_nothing_that_can_restart_says_so() -> None:
    bot = Bot()
    r = S.Runner(as_bot(bot), "restart_game")
    r.main_run = True
    r.run()
    assert "only a plan or a script can" in refusals(bot)[0]


# ---------------------------------------------------------------- today's count
def test_the_count_is_its_own_and_ends_at_the_limit() -> None:
    assert [resume.take_script_restart(HERO, 3) for _ in range(4)] == [1, 2, 3, None]
    assert resume.take_script_restart(HERO, 4) == 4          # the line that allows more
    assert resume.restarts_today(HERO) == 0                 # never one of the lost games' restarts
    assert resume.take_script_restart(settings.character_profile("Bob", 2, "S1"), 1) == 1


def test_a_new_game_day_starts_again() -> None:
    assert resume.take_script_restart(HERO, 1, day="2026-01-01") == 1
    assert resume.take_script_restart(HERO, 1, day="2026-01-01") is None
    assert resume.take_script_restart(HERO, 1, day="2026-01-02") == 1
    assert jsonio.read(str(Path(paths.PROFILES) / resume.SCRIPT_RESTARTS), {})[HERO]["count"] == 1


def test_a_count_that_cannot_be_kept_is_no_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_a: object, **_k: object) -> None:
        raise OSError("read only")
    monkeypatch.setattr(resume.jsonio, "save", refuse)
    with pytest.raises(OSError):
        resume.take_script_restart(HERO, 3)
    monkeypatch.setattr(resume.jsonio, "read", refuse)
    with pytest.raises(OSError):
        resume.take_script_restart(HERO, 3)


# ---------------------------------------------------------------- the run's answer
def quiet(*_args: object) -> None:
    pass


def a_run(kind: str = "script", **flags: Any) -> Run:
    run = Run("restart_game\n", "Again", 7, quiet, quiet)
    run.kind, run.profile = kind, HERO
    for name, value in flags.items():
        setattr(run, name, value)
    return run


@pytest.fixture
def can_log_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "automatic_login_profiles", returning([(HERO, "hero@example.com")]))


def test_the_run_agrees_and_counts(can_log_in: None) -> None:
    run = a_run()
    assert run.allow_restart(2) == "" and run.restart_count == (1, 2)
    assert run.allow_restart(2) == "" and run.restart_count == (2, 2)
    assert "limit of 2" in run.allow_restart(2) and run.restart_count == (2, 2)


@pytest.mark.parametrize(("kind", "flags", "why"), [
    ("tool", {}, "only a plan or a script"),
    ("errand", {}, "only a plan or a script"),
    ("script", {"walk": True}, "only a plan or a script"),
    ("script", {"in_chain": True}, "character chain"),
    ("plan", {"in_transfer": True}, "arnebia transfer"),
    ("script", {"profile": None}, "can't log in"),
])
def test_the_run_refuses(can_log_in: None, kind: str, flags: dict[str, Any], why: str) -> None:
    assert why in a_run(kind, **flags).allow_restart(3)
    assert resume.restarts_today(HERO) == 0 and resume.take_script_restart(HERO, 1) == 1    # nothing counted


def test_refused_with_the_setting_off(can_log_in: None) -> None:
    jsonio.save(paths.SETTINGS, {"restart_lost_games": False})
    assert "unticked" in a_run().allow_restart(3)


def test_refused_for_a_character_without_a_saved_account(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "automatic_login_profiles", returning([]))
    assert "can't log in" in a_run().allow_restart(3)


def test_refused_when_it_cannot_be_counted(can_log_in: None, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_key: str, _most: int) -> int:
        raise OSError("read only")
    monkeypatch.setattr(resume, "take_script_restart", refuse)
    assert "couldn't be counted" in a_run().allow_restart(3)


def test_the_place_left_starts_at_the_first_line_and_keeps_the_schedule() -> None:
    run = a_run(schedule=("s1", "2026-11-02 06:00"), restart_asked=True)
    run.script = S.Runner(as_bot(Bot()), run.text)
    run._settle_place()                                   # pyright: ignore[reportPrivateUsage]
    row = resume.get(HERO)
    assert row is not None and row == {**cast("dict[str, Any]", run.restart_row), "day": daily.game_day()}
    assert row["path"] == [] and row["vars"] == {} and row["restart"] is True
    assert row["schedule"] == ["s1", "2026-11-02 06:00"] and row["text"] == resume.fingerprint(run.text)


def test_stop_at_the_same_moment_keeps_no_place() -> None:
    run = a_run(restart_asked=True)
    run.script = S.Runner(as_bot(Bot()), run.text)
    run.stop()
    resume.save(HERO, {"item": "script:Again", "text": "x"})
    run._settle_place()                                   # pyright: ignore[reportPrivateUsage]
    assert resume.get(HERO) is None and run.restart_row is None


def test_a_run_carried_on_from_it_starts_from_the_top(monkeypatch: pytest.MonkeyPatch) -> None:
    first = a_run(restart_asked=True)
    first.script = S.Runner(as_bot(Bot()), first.text)
    first._settle_place()                                 # pyright: ignore[reportPrivateUsage]
    lines: list[str] = []
    again = a_run(resume_row=resume.get(HERO))

    def log(line: str, **_k: object) -> None:
        lines.append(line)
    monkeypatch.setattr(again, "log", log)
    script = S.Runner(as_bot(Bot()), again.text)
    again._take_place(script)                             # pyright: ignore[reportPrivateUsage]
    assert script.ahead == [] and script.minutes_before == 0.0
    assert lines == ["Again starts again from its first line, its game restarted"]


@pytest.mark.slow
def test_a_script_ends_its_run_to_be_started_again(sim_env: Callable[..., simgame.SimGame],
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    game = sim_env()

    def known() -> list[tuple[str, str]]:
        return [(key, "hero@example.com") for key in settings.profiles()]
    monkeypatch.setattr(settings, "automatic_login_profiles", known)
    soak = simgame.Soak(game, "end_at here\nsay before\nrestart_game\nsay after\non_stop\n  say tidy\nend",
                        watchdog=120)
    soak.run.kind = "script"
    soak.go()
    assert soak.reason == "restarting the game, as the script asked", soak.lines[-15:]
    assert soak.run.restart_asked and not soak.run.failed and not soak.run.ended_by_itself
    said = {line.split("  ", 1)[-1] for line in soak.lines}
    assert "before" in said and "after" not in said and "tidy" not in said
    assert soak.run.restart_row is not None and soak.run.restart_row["restart"] is True
    assert soak.run.restart_count == (1, 3) and game.held_keys() == set() and simgame.errors_logged() == ""
    assert soak.run.tally is not None and soak.run.tally.saved and not soak.run.stop_event.is_set()
    assert not alerts.is_problem(soak.run)              # no alarm: the script asked for it


def test_a_login_the_server_refuses_after_the_restart_opens_nothing_more(monkeypatch: pytest.MonkeyPatch) -> None:
    again = a_run(resume_row={"item": "script:Again", "restart": True})
    assert again._opened_again()                        # pyright: ignore[reportPrivateUsage]
    again.game_lost, again.login_refused = True, 1
    frame, closed = window(monkeypatch)
    revive(frame, again)
    assert closed == [] and frame.carried == [] and frame.said == []


# ---------------------------------------------------------------- the window
class Window(types.SimpleNamespace):
    """The part of the main window a restart uses."""

    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        self.said: list[str] = []
        self.carried: list[tuple[str, dict[str, Any], tuple[str, str]]] = []

    def say(self, text: str, run: object = None, event: bool = False) -> None:
        self.said.append(text)

    def carry_on(self, rows: list[Any], ours_only: bool = False) -> None:
        assert ours_only            # never a game the player has at its login screen
        self.carried.extend(rows)

    def refresh_games(self) -> None: ...
    def update_buttons(self) -> None: ...

    def restarting_game(self, pid: int) -> bool:
        return carry_part.CarryOnMixin.restarting_game(cast(Any, self), pid)

    def cancel_restart(self, pid: int) -> bool:
        return carry_part.CarryOnMixin.cancel_restart(cast(Any, self), pid)

    def cancel_carry_on(self, key: str | None = None) -> bool:
        return carry_part.CarryOnMixin.cancel_carry_on(cast(Any, self), key)

    def item_label(self, item: tuple[str, str]) -> str:
        return item[1]

    def _restart_for_script(self, run: Run) -> None:
        carry_part.CarryOnMixin._restart_for_script(cast(Any, self), run)  # pyright: ignore[reportPrivateUsage]


def window(monkeypatch: pytest.MonkeyPatch, running: tuple[int, ...] = (7,), left: tuple[int, ...] = (),
           close: bool = True) -> tuple[Window, list[list[int]]]:
    closed: list[list[int]] = []
    later: list[Callable[[list[int]], None]] = []

    def close_then(pids: list[int], then: Callable[[list[int]], None], force: bool = False) -> None:
        assert not force               # closed as by its close button first, never ended at once
        closed.append(list(pids))
        if close:
            then(list(left))
        else:
            later.append(then)
    monkeypatch.setattr(agentfix, "close_then", close_then)
    monkeypatch.setattr(gameinstall, "running_games", returning([(pid, "C:/Game") for pid in running]))
    frame = Window(destroyed=False, killing_games=set(), s={}, items=[("script", "Again")], games=[], runs={})
    frame.later = later
    return frame, closed


def ended(**flags: Any) -> Run:
    run = a_run(restart_asked=True, restart_count=(1, 3), **flags)
    run.restart_row = {"item": "script:Again", "text": "x", "restart": True}
    resume.save(HERO, run.restart_row)
    return run


def revive(frame: Window, run: Run) -> None:
    carry_part.CarryOnMixin.revive(cast(Any, frame), run)


def test_the_window_closes_the_game_and_starts_the_script_again(monkeypatch: pytest.MonkeyPatch) -> None:
    frame, closed = window(monkeypatch)
    revive(frame, ended())
    assert closed == [[7]] and frame.carried == [(HERO, {"item": "script:Again", "text": "x", "restart": True},
                                                  ("script", "Again"))]
    assert "1 of 3 today" in frame.said[0]
    assert resume.restarts_today(HERO) == 0                       # not one of the lost games' restarts


def test_a_game_already_closed_is_only_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    frame, closed = window(monkeypatch, running=())
    revive(frame, ended())
    assert closed == [] and len(frame.carried) == 1


def test_a_game_that_will_not_close_is_said_and_not_started(monkeypatch: pytest.MonkeyPatch) -> None:
    frame, _closed = window(monkeypatch, left=(7,))
    revive(frame, ended())
    assert frame.carried == [] and "wouldn't close" in frame.said[-1] and resume.get(HERO) is None


def test_stop_every_bot_while_it_closes_keeps_it_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    frame, closed = window(monkeypatch, close=False)
    revive(frame, ended())
    assert closed == [[7]] and carry_part.CarryOnMixin.cancel_carry_on(cast(Any, frame)) is True
    frame.later[0]([])
    assert frame.carried == [] and resume.get(HERO) is None
    assert "won't be opened again" in frame.said[-1]


def test_stop_on_the_game_while_it_closes_keeps_it_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    frame, _closed = window(monkeypatch, close=False)
    assert not runs_part.stoppable(frame, 7)
    revive(frame, ended())
    assert runs_part.stoppable(frame, 7) and not runs_part.stoppable(frame, 8)
    runs_part.RunsMixin.stop(cast(Any, frame), 8)          # another game's Stop: nothing of this one
    assert runs_part.stoppable(frame, 7) and resume.get(HERO) is not None
    runs_part.RunsMixin.stop(cast(Any, frame), 7)
    assert "won't be opened again" in frame.said[-1] and resume.get(HERO) is None
    assert not runs_part.stoppable(frame, 7)
    frame.later[0]([])
    assert frame.carried == []


def test_closing_the_game_by_force_while_it_restarts_keeps_it_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    frame, _closed = window(monkeypatch, close=False)
    revive(frame, ended())
    carry_part.forget_look(frame, 7)
    assert "won't be opened again" in frame.said[-1] and resume.get(HERO) is None
    frame.later[0]([])
    assert frame.carried == []


def test_once_closed_the_game_has_nothing_left_for_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    frame, _closed = window(monkeypatch)
    revive(frame, ended())
    assert not runs_part.stoppable(frame, 7) and len(frame.carried) == 1
    said = len(frame.said)
    runs_part.RunsMixin.stop(cast(Any, frame), 7)
    assert len(frame.said) == said and resume.get(HERO) is not None


def test_stop_before_the_window_hears_of_it_keeps_it_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    frame, closed = window(monkeypatch)
    run = ended()
    run.stop()
    revive(frame, run)
    assert closed == [] and frame.carried == [] and resume.get(HERO) is None


def test_uncle_farmer_closing_keeps_the_place_for_its_next_start(monkeypatch: pytest.MonkeyPatch) -> None:
    frame, closed = window(monkeypatch)
    revive(frame, ended(app_closing=True))
    assert closed == [] and resume.get(HERO) is not None


def test_a_script_deleted_meanwhile_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    frame, closed = window(monkeypatch)
    frame.items = []
    revive(frame, ended())
    assert closed == [] and frame.carried == [] and "isn't there any more" in frame.said[-1]


def test_the_restarted_run_keeps_the_schedule_mark() -> None:
    starts: list[dict[str, Any]] = []
    frame = types.SimpleNamespace(runs={}, carry_back={}, carry_ours=set())

    def account_wait(_key: str, _item: object) -> None:
        return None

    def login_window(_profile: str, ours_only: bool = False) -> tuple[int, str]:
        return 9, ""
    frame._account_wait = account_wait
    frame.automatic_login_window = login_window

    def start(pid: int, item: Any, **kw: Any) -> str:
        starts.append(kw)
        frame.runs[pid] = types.SimpleNamespace(title=item[1])
        return "Starting"
    frame.start = start
    row = {"item": "script:Again", "restart": True, "schedule": ["s1", "2026-11-02 06:00"]}
    assert carry_part.CarryOnMixin.carry_one(cast(Any, frame), HERO, row, ("script", "Again")) is None
    assert starts[0]["schedule_mark"] == ("s1", "2026-11-02 06:00") and starts[0]["resume_row"] is row
