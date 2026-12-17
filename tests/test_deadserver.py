# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""A server that died with the connection open (2026-12-01): known by its missing answers, logged out
of as a player does, and waited for - and never for a server that is only slow, or a run that waits."""

from __future__ import annotations

import threading
import types
from typing import Any

import pytest
from conftest import as_bot, Clock
from test_reading import clock as _clock
from test_restarts import Away, CLOSED, HERE

from unclefarmer import settings
from unclefarmer.clock import CLOCK
from unclefarmer.engine import deadserver as D, logout, restarts, takeback
from unclefarmer.engine.botparts.base import GameLost, Stopped, WrongCharacter
from unclefarmer.engine.botparts.reading import ReadingMixin

LOG_OUT, ACCOUNT = logout.log_out, logout.account           # the real ones (menu() puts others in their place)
clock = _clock           # the fixture that moves the bot's clock by hand


class Dead(Away):
    """A run whose server stops answering at `dies` and is back at `back_after`, the connection open."""

    def __init__(self, clock: Clock, back_after: float = 9e6, dies: float = 0.0) -> None:
        super().__init__(clock, back_after)
        self.agent_version = 84
        self.dies = clock.now + dies
        self.answer: float | None = clock.now
        self.asks: list[float] = []
        self.reply = "asked"
        self.sending = False                     # does the server still send things of its own?
        self.profile_key = settings.character_profile("Hero", 4242, "S1")
        self.boxes = 0                           # text boxes in the way, each closed by one Escape
        self.closed_menus = 0
        self.sent: list[str] = []
        self.ending = "refused: the connection is closed already"
        self.link.answers["mem self"] = HERE
        self.switched: list[float] = []
        real = self.link.json

        def json(line: str) -> Any:
            if line == "notices":
                ms = -1 if self.answer is None else (self.ticks.now - self.answer) * 1000
                return {"ok": True, "announcement": 0, "answered_ms": ms,
                        "quiet_ms": 0 if self.sending or ms < 0 else ms}
            if line == "input":
                return {"ok": True, "open": self.boxes > 0, "mode": 5}
            if line == "mem state":
                return {"ok": True, **real("mem self")} if "error" not in real("mem self") else real("mem self")
            return real(line)

        def send(line: str) -> str:
            self.sent.append(line)
            if line == "ask vitals":
                self.asks.append(self.ticks.now)
                if self.reply == "asked" and self.alive():
                    self.answer = self.ticks.now
                return self.reply
            if line == "typeesc":
                self.boxes -= 1
            if line == "endconnection":
                if self.ending == "ended":
                    self.link.answers["mem self"] = CLOSED
                return self.ending
            return "ok"
        self.link.json = json                    # type: ignore[method-assign]
        self.link.send = send                    # type: ignore[method-assign]

    def alive(self) -> bool:
        return self.ticks.now < self.dies or self.ticks.now >= self.back_at

    def sleep(self, seconds: float) -> None:
        self.ticks.advance(seconds)
        self._check_server()

    def close_dialogs(self) -> bool:
        self.closed_menus += 1
        return True

    def play(self, seconds: float) -> float:
        """The run's checks for that long; when the time came to it."""
        end = self.ticks.now + seconds
        while self.ticks.now < end and not self.switched:
            self.check()
            self.ticks.advance(1.0)
        return self.ticks.now


@pytest.fixture(autouse=True)
def menu(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The setting menu's Switch account: works (why None), or says why not."""
    state: dict[str, Any] = {"why": None, "who": ("hero@example.com", 4242, "S1")}

    def log_out(bot: Any) -> str | None:
        bot.switched.append(bot.ticks.now)
        if isinstance(state["why"], Exception):
            raise state["why"]
        if callable(state["why"]):
            return str(state["why"](bot))
        if state["why"] is None:
            bot.link.answers["mem self"] = CLOSED
        return state["why"]
    monkeypatch.setattr(logout, "log_out", log_out)
    monkeypatch.setattr(logout, "account", lambda _bot: state["who"])  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    return state


def test_a_dead_server_is_logged_out_of_and_waited_for(clock: Clock) -> None:
    b, start = Dead(clock, back_after=5400, dies=100), clock.now
    b.play(400)
    took = b.switched[0] - start
    assert 100 + D.DEAD <= took <= 100 + D.SILENT + D.LOOK_EVERY + D.DEAD + D.ASK_GAP + 2
    assert clock.now - start >= 5400                         # the wait was inside the check
    assert b.link.answers["mem self"] == HERE and b.let_go_calls
    assert b.paused_results == ["pause", "resume"] and "outage" not in b.__dict__
    assert b.spoken[0] == "the server doesn't answer: waiting for it to come back"
    assert b.spoken[-1].startswith("the server is back after")
    assert D.watch(as_bot(b)).wrong == 0
    assert [x for x in b.sent if x.startswith(("key", "slot"))] == []      # no key to pile up in a hung game


def test_a_server_that_answers_is_never_left(clock: Clock) -> None:
    b = Dead(clock, dies=9e6)
    b.play(3600)
    assert not b.switched and len(b.asks) < 130              # asked now and then, as nothing else did
    b.answer = None                                          # never answered: nothing to judge by
    b.asks.clear()
    b.play(600)
    assert not b.switched and not b.asks


def test_a_short_silence_passes(clock: Clock) -> None:
    b = Dead(clock, back_after=80, dies=20)                  # no answer for over a minute
    b.play(900)
    assert not b.switched and b.asks


def test_a_dungeon_is_given_longer(clock: Clock) -> None:
    b, start = Dead(clock), clock.now
    b.in_instance = True
    b.play(D.DEAD_INSIDE)
    assert not b.switched
    b.back_at = clock.now + 600
    b.play(120)
    assert b.switched and b.switched[0] - start >= D.DEAD_INSIDE


def test_the_count_starts_again_after_a_pause_or_a_sleeping_pc(clock: Clock) -> None:
    b = Dead(clock)
    b.play(80)
    assert not b.switched and len(b.asks) >= D.ASKS
    clock.advance(7200)
    b.back_at = clock.now + 3                                # the PC woke up, and the connection with it
    b.play(600)
    assert not b.switched


@pytest.mark.parametrize("waits", [
    {"outage": restarts.Outage(0.0)},
    {"_once": "end"},
    {"player_here": True},
    {"profile_key": "Hero"},                                 # its id isn't known: no way back
    {"reconnect": None},
    {"waiting_until": 9e9},
    {"agent_version": 83},
])
def test_nothing_is_asked_when_there_is_nothing_to_find_out(clock: Clock, waits: dict[str, Any]) -> None:
    b = Dead(clock)
    b.__dict__.update(waits)
    b.play(600)
    assert not b.asks and not b.switched


def test_not_while_the_character_is_someone_elses(clock: Clock) -> None:
    b = Dead(clock)
    back = takeback.TakeBack()
    back.gone(clock.now)
    b.__dict__["take_back"] = back
    b.play(600)
    assert not b.asks and not b.switched


def test_a_request_that_never_went_out_is_no_missing_answer(clock: Clock) -> None:
    b = Dead(clock)
    b.reply = "error: our id isn't known yet"
    b.play(600)
    assert not b.switched


def test_a_connection_closed_by_then_is_the_usual_reconnects(clock: Clock) -> None:
    b = Dead(clock)
    b.link.answers["mem self"] = CLOSED
    b.play(600)
    assert not b.switched


@pytest.mark.parametrize("who", [None, ("hero@example.com", 4242, "S1")])
def test_without_the_menu_the_agent_ends_the_connection(clock: Clock, menu: dict[str, Any], who: Any) -> None:
    menu.update(why="the setting menu didn't open", who=who)
    b = Dead(clock, back_after=1200)
    b.ending = "ended"
    start = clock.now
    while b.link.answers["mem self"] != HERE or clock.now - start < 1200:
        b.check()
        clock.advance(1.0)
    assert bool(b.switched) == (who is not None)
    assert b.paused_results == ["pause", "resume"]


def test_a_game_that_hangs_altogether_is_opened_again(clock: Clock, menu: dict[str, Any]) -> None:
    menu["why"] = "the setting menu didn't open"
    b = Dead(clock)
    b.ending = "refused: the connection couldn't be ended"
    with pytest.raises(GameLost) as e:
        b.play(600)
    assert not e.value.refused and "couldn't be ended" in str(e.value)
    assert not e.value.connection           # closed and opened: its dead world would pass for "back on line"
    assert not D.watch(as_bot(b)).leaving


def test_stop_during_the_wait_ends_it(clock: Clock) -> None:
    b = Dead(clock)
    real = b.sleep

    def sleep(seconds: float) -> None:
        real(seconds)
        if clock.now > 2000 and b.switched:
            b.stop_event.set()
        ReadingMixin.check(b)
    b.sleep = sleep                              # type: ignore[method-assign]
    with pytest.raises(Stopped) as e:
        b.play(600)
    assert e.value.final and "stopped by you" in str(e.value)


def test_a_server_that_was_there_after_all_is_left_twice_at_most(clock: Clock) -> None:
    b = Dead(clock)                              # it never answers that request, and lets us in at once
    b.back_at = clock.now
    b.sending = True
    b.reply = "error: too soon"
    for _n in range(5):
        b.switched.clear()
        b.play(600)
    assert D.watch(as_bot(b)).wrong == D.WRONG and not b.switched
    assert len([x for x in b.lines if "after all" in x]) == 1


def test_short_cuts_dont_switch_it_off_for_good(clock: Clock) -> None:
    b = Dead(clock)
    for _n in range(2):
        b.dies, b.back_at = clock.now + 50, clock.now + 160
        b.switched.clear()
        b.play(1000)
        assert b.switched
    assert D.watch(as_bot(b)).wrong == 0
    b.dies, b.back_at = clock.now + 7200, clock.now + 12600
    b.switched.clear()
    b.play(7200 + 600)
    assert b.switched


def test_a_walk_of_the_runs_own_is_watched_too(clock: Clock) -> None:
    b = Dead(clock, back_after=600)
    b.__dict__["walk_only"] = True               # on the way to a dungeon
    b.play(400)
    assert b.switched


def test_a_server_that_answers_again_meanwhile_changes_nothing(clock: Clock, menu: dict[str, Any]) -> None:
    menu["why"] = "the setting menu didn't open"
    b = Dead(clock)
    b.ending = "refused: the server answers"
    b.play(200)
    assert b.switched and b.closed_menus and b.paused_results == [] and not D.watch(as_bot(b)).leaving
    assert "the server answers again: going on" in b.lines


def test_a_connection_that_closed_and_came_back_under_the_menu(clock: Clock, menu: dict[str, Any]) -> None:
    def why(bot: Any) -> str:
        bot.pause_moves += 1                     # what _server_back does
        return "the setting menu has no Switch account"
    menu["why"] = why
    b = Dead(clock)
    b.play(200)
    assert b.switched and "endconnection" not in b.sent       # it would end the new connection


@pytest.mark.parametrize("error", [Stopped("key f1 didn't work", final=True), Stopped("the menu can't be read")])
def test_a_menu_that_fails_leaves_it_to_the_agent(clock: Clock, menu: dict[str, Any], error: Exception) -> None:
    menu["why"] = error
    b = Dead(clock, back_after=600)
    b.ending = "ended"
    b.play(400)
    assert b.switched and b.paused_results == ["pause", "resume"]


def test_the_days_end_and_another_character_are_passed_on(clock: Clock, menu: dict[str, Any]) -> None:
    menu["why"] = WrongCharacter("Bob is logged in now")
    with pytest.raises(WrongCharacter):
        Dead(clock).play(400)

    def day(bot: Any) -> str:
        bot.daily_done = True
        raise Stopped("the day's farming is over")
    menu["why"] = day
    with pytest.raises(Stopped, match="day's farming"):
        Dead(clock).play(400)


@pytest.mark.parametrize("boxes", [2, 50])
def test_an_open_text_box_is_no_wait_for_ever(clock: Clock, boxes: int) -> None:
    b = Dead(clock, back_after=600)
    b.boxes, b.ending = boxes, "ended"
    b.play(1000)
    assert bool(b.switched) == (boxes == 2) and b.paused_results == ["pause", "resume"]


# ---------------------------------------------------------------- a run that stopped by itself
def test_a_run_that_stopped_on_a_live_server_ends_at_once(clock: Clock) -> None:
    b, start = Dead(clock, dies=9e6), clock.now
    assert D.settle(as_bot(b)) is False and clock.now - start < 2 and not b.switched


def test_a_run_that_stopped_on_a_dead_server_waits_for_it(clock: Clock) -> None:
    b, start = Dead(clock, back_after=3600), clock.now
    b.answer = start - 1                                     # it died just now: no silence to go by yet
    assert D.settle(as_bot(b)) is True
    assert b.switched and D.DEAD <= b.switched[0] - start <= D.DEAD + 10 and clock.now - start >= 3600


def test_a_connection_that_closed_by_then_is_waited_for_the_same(clock: Clock) -> None:
    b = Dead(clock, back_after=3600)
    b.answer = clock.now - 1
    b.link.answers["mem self"] = CLOSED
    b.__dict__["me"] = lambda: b._read("mem self", lambda s: "error" not in s)
    assert D.settle(as_bot(b)) is True and not b.switched and b.link.answers["mem self"] == HERE


def test_stop_ends_the_question(clock: Clock) -> None:
    b = Dead(clock)
    b.stop_event.set()
    assert D.settle(as_bot(b)) is False and not b.switched


@pytest.mark.parametrize("outcome, lost, refused", [
    (True, True, 0), (False, False, 0), (GameLost("over", refused=-11), True, -11), (Stopped("stopped by you"), False, 0)])
def test_the_runner_carries_such_a_run_on(monkeypatch: pytest.MonkeyPatch, outcome: Any, lost: bool, refused: int) -> None:
    from test_runner import reconnecting, ReconnectLink
    run, _lines = reconnecting(monkeypatch, ReconnectLink())
    guarded: list[bool] = []

    def settle(_bot: Any) -> bool:
        if isinstance(outcome, Exception):
            raise outcome
        return bool(outcome)

    def check_game(force: bool = False) -> None: ...

    def guard(_bot: Any, finish: bool = True) -> None:
        guarded.append(finish)
    monkeypatch.setattr(D, "settle", settle)
    monkeypatch.setattr(run, "guard", guard)
    run.bot = as_bot(types.SimpleNamespace(check_game=check_game))
    assert run._stopped(Stopped("couldn't respawn")) == "couldn't respawn"
    assert run.game_lost == lost and run.login_refused == refused and bool(guarded) != lost
    assert run.ended_by_itself != lost


def test_stop_ends_the_logout_at_once(clock: Clock) -> None:
    stop = threading.Event()
    stop.set()
    reads: list[str] = []

    def json(line: str) -> dict[str, Any]:
        reads.append(line)
        return {"ok": True}

    def nothing(*_a: Any) -> dict[str, Any]:
        return {"open": 1}
    bot = types.SimpleNamespace(a=types.SimpleNamespace(json=json), clock=CLOCK, stop_event=stop, close_dialogs=nothing,
                                tap_key=nothing, dialog=nothing, choose=nothing, sleep=nothing)
    with pytest.raises(Stopped, match="stopped by you"):
        LOG_OUT(as_bot(bot))
    assert len(reads) == 1


def test_the_players_own_login_is_waited_for_after_a_wait(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_logout_wait import Bot, Link
    link = Link()
    bot, busy = Bot(link), [8]                   # tries: more than the five a failure gets
    real = logout.log_in

    def log_in(b: Any, who: Any) -> str | None:
        if busy[0]:
            busy[0] -= 1
            return "a login by hand is under way"
        return real(b, who)
    monkeypatch.setattr(logout, "log_in", log_in)
    monkeypatch.setattr(logout, "log_out", LOG_OUT)
    monkeypatch.setattr(logout, "account", ACCOUNT)
    logout.wait_out(as_bot(bot), 5, "Bob", lambda _line: None)
    assert link.inside and not [x for x in bot.lines if "didn't work" in x]


def test_the_account_goes_with_the_reconnect(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_runner import reconnecting, ReconnectLink
    from unclefarmer.engine import runner as R
    asked: list[str] = []

    class Link(ReconnectLink):
        def json(self, line: str) -> dict[str, Any]:
            asked.append(line)
            return super().json(line)
    run, _lines = reconnecting(monkeypatch, Link(refusal="a login by hand is under way"))
    profile: dict[str, Any] = {"login_email": "hero@example.com"}
    monkeypatch.setattr(settings, "load_profile", lambda _key: profile)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    bot = types.SimpleNamespace()
    assert run._reconnect_saved_character(as_bot(bot), R.AGENT_RECONNECT) is False
    assert asked == ["reconnect 4242 hero@example.com S1"]
    assert not hasattr(bot, "server_down")                   # another's login tells nothing about the server
    profile.clear()
    run._reconnect_saved_character(as_bot(bot), R.AGENT_RECONNECT)
    assert asked[-1] == "reconnect 4242"
