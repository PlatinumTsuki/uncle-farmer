# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""A character logged in from somewhere else is taken back: at once the first times, every few
minutes when the other person insists, never when the server won't let the account in. And a pause
with the connection gone: one pause, no reading that waits, no login behind the player's back."""

from __future__ import annotations

import threading
import types
from typing import Any, cast

import pytest
from conftest import as_bot, Clock
from test_reading import OnceSet, Read, Seq
from test_runner import reconnecting, ReconnectLink

from unclefarmer import errors, settings
from unclefarmer.engine import runner as R, takeback
from unclefarmer.engine.botparts import reading
from unclefarmer.engine.botparts.base import GameLost, PausedUnread, Stopped
from unclefarmer.stats import Tally

CLOSED = {"error": "noworld: the game's connection is closed"}
HERE = {"id": 4242}


def good(r: dict[str, Any]) -> bool:
    return "error" not in r


# ------------------------------------------------------------------ how often
def test_three_times_at_once_then_every_five_minutes() -> None:
    t = takeback.TakeBack()
    now = 1000.0
    for _i in range(takeback.AT_ONCE):
        t.gone(now)
        assert t.wait(now) == 0.0
        t.done(now)
        now += 10
    t.gone(now)
    assert t.wait(now) == takeback.LATER
    assert t.wait(now + 100) == takeback.LATER - 100       # asked again meanwhile: the same wait goes on
    now += takeback.LATER
    assert t.wait(now) == 0.0                              # its time has come
    t.done(now)
    t.gone(now + 10)
    assert t.wait(now + 10) == takeback.LATER              # taken again at once: five minutes again


def test_failed_tries_stay_five_minutes_apart_however_long() -> None:
    """The minutes spent waiting for the character never count as minutes it was kept."""
    t = takeback.TakeBack()
    for _i in range(takeback.AT_ONCE):
        t.done(1000.0)
    now = 1010.0
    for _try in range(8):
        t.gone(now)
        assert t.wait(now) == takeback.LATER
        now += takeback.LATER
        t.gone(now)
        assert t.wait(now) == 0.0                          # this try fails
        now += 10


def test_kept_for_ten_minutes_it_is_a_new_story() -> None:
    t = takeback.TakeBack()
    for _i in range(takeback.AT_ONCE):
        t.done(1000.0)
    t.gone(1000.0 + takeback.HELD)
    assert t.wait(1000.0 + takeback.HELD) == 0.0 and t.times == 0


def test_only_reasons_no_try_gets_past_are_refusals() -> None:
    for code in (-2, -3, -5, -6, -7, -8, -9, -12):
        assert takeback.refused(code)
    for code in (0, -1, -4, -10, takeback.ELSEWHERE, -13, 7):
        assert takeback.refused(code) is None


# ------------------------------------------------------------------ in the run
class Taken(Read):
    """A run whose game is closed and opened by the test: `kick` takes the character away."""

    def __init__(self, clock: Clock, code: int = takeback.ELSEWHERE, works: bool = True) -> None:
        super().__init__()
        self.ticks, self.works = clock, works
        self.agent_version = takeback.AGENT_KICKED
        self.character = "Hero"
        self.tries: list[float] = []
        self.link.answers["kicked"] = {"ok": True, "code": code}
        self.reconnect = self.login
        self.kick()

    def kick(self) -> None:
        self.link.answers["mem self"] = CLOSED

    def login(self) -> bool:
        self.tries.append(self.ticks.now)
        if self.works:
            self.link.answers["mem self"] = HERE
        return self.works

    def sleep(self, seconds: float) -> None:
        self.ticks.advance(seconds)
        if len(self.sleeps) > 40000:
            raise AssertionError("waits for ever")
        self.sleeps.append(seconds)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(reading.ReadingMixin, "clock", c, raising=False)
    return c


def test_taken_by_someone_it_is_taken_back_at_once_and_said(clock: Clock) -> None:
    b = Taken(clock)
    start = clock.now
    assert b._read("mem self", good) == HERE
    assert len(b.tries) == 1 and b.tries[0] - start < 1.0
    assert b.spoken == ["Hero was logged in from somewhere else: taking it back"]


def test_someone_who_insists_gets_five_minutes_between_tries(clock: Clock) -> None:
    b = Taken(clock)
    for _i in range(takeback.AT_ONCE + 2):
        b.kick()
        assert b._read("mem self", good) == HERE           # the wait is longer than the usual patience
        clock.advance(5)
    gaps = [b.tries[i + 1] - b.tries[i] for i in range(len(b.tries) - 1)]
    assert all(g < 10 for g in gaps[:2])
    assert all(takeback.LATER <= g < takeback.LATER + 10 for g in gaps[2:])
    assert "Hero was logged in from somewhere else again: trying to take it back in 5 minutes" in b.spoken


def test_a_login_that_fails_is_tried_again_and_told_once(clock: Clock) -> None:
    b = Taken(clock, works=False)
    with pytest.raises(GameLost) as e:
        b._read("mem self", good)
    assert len(b.tries) > 10 and not e.value.refused and e.value.connection
    assert len(b.spoken) == 1


def test_waiting_for_the_game_is_never_silent(clock: Clock) -> None:
    b = Taken(clock, code=0, works=False)
    with pytest.raises(GameLost):
        b._read("mem self", good)
    waits = [x for x in b.lines if x.startswith("still waiting for the game: noworld")]
    assert 4 <= len(waits) <= 6                             # about one a minute


def test_a_banned_account_ends_the_run_without_a_try(clock: Clock) -> None:
    b = Taken(clock, code=-12)
    with pytest.raises(GameLost) as e:
        b._read("mem self", good)
    assert b.tries == [] and e.value.refused == -12 and "banned" in str(e.value)


def test_an_ordinary_drop_is_logged_back_in_as_before(clock: Clock) -> None:
    for version, code in ((takeback.AGENT_KICKED, 0), (takeback.AGENT_KICKED - 1, takeback.ELSEWHERE)):
        b = Taken(clock, code=code)
        b.agent_version = version                           # an older agent isn't asked
        assert b._read("mem self", good) == HERE
        assert len(b.tries) == 1 and b.spoken == []


def test_an_answer_that_is_no_number_is_no_reason(clock: Clock) -> None:
    b = Taken(clock)
    for answer in ({}, {"error": "unknown"}, {"ok": True, "code": None}, "refused", None):
        b.link.answers["kicked"] = answer
        assert b._kick_code() == 0


def test_the_days_end_ends_the_wait(clock: Clock) -> None:
    b = Taken(clock)
    b.daily_stop_at = clock.now - 1
    for _i in range(takeback.AT_ONCE):
        b.kick()
        assert b._read("mem self", good) == HERE
    b.kick()
    with pytest.raises(GameLost) as e:
        b._read("mem self", good)
    assert e.value.refused and "day's farming is over" in str(e.value)


def test_a_run_walking_home_before_the_days_end_still_waits(clock: Clock) -> None:
    b = Taken(clock)
    b.daily_done = True                                     # (finish() sets it for its way home)
    b.daily_stop_at = clock.now + 90000
    for _i in range(takeback.AT_ONCE + 1):
        b.kick()
        assert b._read("mem self", good) == HERE
    assert b.tries[-1] - b.tries[-2] >= takeback.LATER


@pytest.mark.parametrize("flag", ["stop_event", "paused"])
def test_stopped_or_paused_the_character_is_left_to_whoever_has_it(clock: Clock, flag: str) -> None:
    b = Taken(clock)
    getattr(b, flag).set()
    with pytest.raises(GameLost):
        b._read("mem self", good)
    assert b.tries == [] and b.spoken == []


def test_the_readings_at_the_end_never_bring_the_character_back(clock: Clock) -> None:
    b = Taken(clock)
    b._once = "end"
    with pytest.raises(PausedUnread):
        b._read("mem self", good)
    assert b.tries == [] and b.sleeps == []
    b.link.answers["mem self"] = Seq({"error": "busy: a list is changing"}, HERE)
    assert b._read("mem self", good) == HERE                # a busy moment is still waited out


def test_a_login_of_our_own_isnt_fought(clock: Clock) -> None:
    b = Taken(clock)
    b.taken_by_us = lambda: True
    with pytest.raises(GameLost) as e:
        b._read("mem self", good)
    assert b.tries == [] and e.value.refused and "another game on this PC" in str(e.value)


def test_a_try_called_failed_that_worked_still_counts(clock: Clock) -> None:
    b = Taken(clock)

    def late() -> bool:
        b.tries.append(clock.now)
        b.link.answers["mem self"] = HERE                   # in after all, a moment after the time was up
        return False
    b.reconnect = late
    for n in (1, 2):
        b.kick()
        assert b._read("mem self", good) == HERE
        assert b.take_back.times == n                       # type: ignore[attr-defined]
    assert len(b.spoken) == 2


def test_at_the_characters_list_it_is_tried_again_at_once(clock: Clock) -> None:
    """A try that connected but didn't get in: the account is in with no character (id 0), where the
    agent only has to choose it. Given up after 5 s before, and the game opened again."""
    b = Taken(clock)
    answers = [False, True]

    def second() -> bool:
        b.tries.append(clock.now)
        works = answers.pop(0)
        b.link.answers["kicked"] = {"ok": True, "code": 0}
        b.link.answers["mem self"] = HERE if works else {"error": "noplayer: id 0 not in the entity map"}
        return works
    b.reconnect = second
    assert b._read("mem self", good) == HERE
    assert len(b.tries) == 2 and b.tries[1] - b.tries[0] < 12


def test_no_kind_of_error_ends_the_wait_between_two_tries(clock: Clock) -> None:
    b = Taken(clock)
    for _i in range(takeback.AT_ONCE):
        b.kick()
        b._read("mem self", good)
    b.link.answers["mem self"] = Seq(CLOSED, {"error": "noworld: not logged in"})
    assert b._read("mem self", good) == HERE


# ------------------------------------------------------------------ paused with the game gone
class PausedRead(Read):
    """The real sleep, whose check() pauses: the way a pause used to open another one inside it."""

    def __init__(self, clock: Clock) -> None:
        super().__init__()
        self.tries = 0
        self.reconnect = self.login
        self.paused = OnceSet()
        self.link.send_answers["speech"] = "on"
        self.results = Tally("Hero", "Night", clock=clock)
        self.tally = self.results

    def login(self) -> bool:
        self.tries += 1
        return False

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        if len(self.sleeps) > 5000:
            raise AssertionError("waits for ever")
        self._clock_on(seconds)
        self.check()

    def _clock_on(self, seconds: float) -> None:
        self.clock.sleep(seconds)

    def bag_rows(self) -> list[dict[str, Any]]:
        return []


@pytest.mark.parametrize("testing", [True, False])
def test_a_pause_with_the_connection_gone_is_one_pause(clock: Clock, monkeypatch: pytest.MonkeyPatch,
                                                       testing: bool) -> None:
    if not testing:
        monkeypatch.delenv(errors.TESTING_ENV, raising=False)      # as players run it: errors carried on
    b = PausedRead(clock)
    b.link.answers["mem self"] = Seq(CLOSED, HERE)
    b.link.answers["mem map"] = {"id": 5121}
    b.check()
    assert b.lines == ["paused", "going on"]
    assert b.tries == 0                                     # nothing logged in while the player has the game
    assert b._once == "" and b.results.doing is not None    # the results go on after it


def test_a_pause_in_the_middle_of_a_map_change_is_one_pause(clock: Clock) -> None:
    b = PausedRead(clock)
    b.link.answers["mem self"] = HERE
    b.link.answers["mem map"] = Seq(*[{"id": 0}] * 6, {"id": 5121})
    b.check()
    assert b.lines == ["paused", "going on"] and b.results.doing is not None


def test_the_days_end_found_on_going_on_is_not_swallowed(clock: Clock) -> None:
    """It fires once: lost in the pause's own reading, the run farmed on past it."""
    b = PausedRead(clock)
    b.daily_stop_at = clock.now + 2
    b.link.answers["mem map"] = {"id": 5121}
    b.link.answers["mem self"] = CLOSED
    with pytest.raises(Stopped) as e:
        b.check()
    assert "the day's farming is over" in str(e.value) and b.results.doing is not None


# ------------------------------------------------------------------ the login itself
def login(run: R.Run) -> bool:
    return run._reconnect_saved_character(as_bot(types.SimpleNamespace()), R.AGENT_RECONNECT)


def test_a_login_that_never_ends_is_given_up_and_said(monkeypatch: pytest.MonkeyPatch) -> None:
    class Endless(ReconnectLink):
        looks = 0

        def json(self, line: str) -> dict[str, Any]:
            if line == "autologinstatus":
                self.looks += 1
                return {"running": True, "status": "loading character"}
            return super().json(line)
    link = Endless()
    run, lines = reconnecting(monkeypatch, link)

    def at_once(_seconds: float) -> bool:
        return False
    monkeypatch.setattr(run.stop_event, "wait", at_once)
    assert login(run) is False
    assert link.looks == int(R.LOGIN_MOST / 0.25)
    assert any("it never ended (loading character)" in x for x in lines)


def test_a_login_whose_link_fails_leaves_a_line(monkeypatch: pytest.MonkeyPatch) -> None:
    class Broken(ReconnectLink):
        def json(self, line: str) -> dict[str, Any]:
            raise OSError("no answer")
    run, lines = reconnecting(monkeypatch, Broken())
    assert login(run) is False and any("no answer" in x for x in lines)


def test_a_refused_account_is_known_to_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    run, _lines = reconnecting(monkeypatch, ReconnectLink())
    run._stopped(GameLost("banned", connection=True, refused=-12))
    assert run.game_lost and run.lost_connection and run.login_refused == -12
    run.login_refused = 0
    run._lost_while_guarding(GameLost("banned", connection=True, refused=-12))
    assert run.login_refused == -12
    run._stopped(GameLost("dropped", connection=True))
    assert run.game_lost and not run.login_refused
    assert isinstance(GameLost("x"), Stopped)


def test_no_login_starts_once_the_run_is_stopped_or_paused(monkeypatch: pytest.MonkeyPatch) -> None:
    class Noted(ReconnectLink):
        def __init__(self) -> None:
            super().__init__()
            self.asked: list[str] = []

        def json(self, line: str) -> dict[str, Any]:
            self.asked.append(line)
            return super().json(line)
    link = Noted()
    run, _lines = reconnecting(monkeypatch, link)
    paused = threading.Event()
    paused.set()
    assert run._reconnect_saved_character(as_bot(types.SimpleNamespace(paused=paused)), R.AGENT_RECONNECT) is False
    run.stop_event.set()
    assert login(run) is False
    assert link.asked == []


def test_our_own_games_are_asked_who_has_the_account(monkeypatch: pytest.MonkeyPatch) -> None:
    run, _lines = reconnecting(monkeypatch, ReconnectLink())

    def saved(_name: str) -> dict[str, str]:
        return {"login_email": "Hero@example.com"}
    monkeypatch.setattr(settings, "load_profile", saved)
    games: dict[int, tuple[str, dict[str, Any]] | None] = {
        7: ("hero@example.com", HERE),                      # this run's own game
        8: ("bob@example.com", {"id": 5}), 9: None}         # another account, a game that doesn't answer
    monkeypatch.setattr(R, "agents", lambda: [(1, pid, "s") for pid in games])

    class Other:
        def __init__(self, pid: int, timeout: float) -> None:
            game = games[pid]
            if game is None:
                raise OSError("busy")
            self.game = game

        def __enter__(self) -> Other:
            return self

        def __exit__(self, *_exc: object) -> None:
            pass

        def json(self, line: str) -> dict[str, Any]:
            return {"email": self.game[0]} if line == "loginaccount" else self.game[1]
    monkeypatch.setattr(R, "AgentLink", Other)
    assert run._ours_has_it() is False
    games[10] = ("hero@example.com", {"error": "noworld: not logged in"})    # only chosen at its sign-in screen
    assert run._ours_has_it() is False
    games[10] = ("hero@example.com", {"id": 6})
    assert run._ours_has_it() is True


@pytest.mark.parametrize("mine, theirs, busy", [
    ("S1", 2, False),       # the account's other server: both can be in
    ("S1", 1, True), ("S2", 2, True),
    ("S1", None, True),     # a game that can't tell its server counts as the same one
    ("", 2, True),          # ... and so does a character whose server isn't known
])
def test_the_account_is_ours_only_on_the_same_server(monkeypatch: pytest.MonkeyPatch, mine: str,
                                                     theirs: int | None, busy: bool) -> None:
    run, _lines = reconnecting(monkeypatch, ReconnectLink())
    run.profile = settings.character_profile("Hero", 7, mine)

    def saved(_name: str) -> dict[str, str]:
        return {"login_email": "hero@example.com"}
    monkeypatch.setattr(settings, "load_profile", saved)
    monkeypatch.setattr(R, "agents", lambda: [(1, 8, "s")])

    class Other:
        def __init__(self, pid: int, timeout: float) -> None:
            pass

        def __enter__(self) -> Other:
            return self

        def __exit__(self, *_exc: object) -> None:
            pass

        def json(self, line: str) -> dict[str, Any]:
            if line == "server":
                return {"ok": True} if theirs is None else {"ok": True, "chosen_server": theirs}
            return {"email": "hero@example.com"} if line == "loginaccount" else {"id": 6}
    monkeypatch.setattr(R, "AgentLink", Other)
    assert run._ours_has_it() is busy


def test_a_banned_account_keeps_no_place(monkeypatch: pytest.MonkeyPatch) -> None:
    cleared: list[object] = []
    monkeypatch.setattr(R.resume, "clear", cleared.append)
    for code, gone in ((-12, 1), (-2, 0)):                  # (a game too old is updated, then carried on)
        cleared.clear()
        run, _lines = reconnecting(monkeypatch, ReconnectLink())
        run.script = cast(Any, object())
        run._stopped(GameLost("refused", connection=True, refused=code))
        run._settle_place()
        assert len(cleared) == gone
