"""The `wait` command: log out by the setting menu, wait, log back in with the saved account and
go on; and one action at a time ("Busy")."""
from __future__ import annotations

import collections
import queue
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from unclefarmer import messages
from unclefarmer.engine import logout
from unclefarmer.engine.botparts.base import Stopped
from unclefarmer.engine.runner import Run as RealRun
from conftest import Clock, HostStub, as_bot, as_kind, returning

HERO = 4242


class Link:
    """The game: in the world until Switch account, at the login screen until autologin."""

    def __init__(self, login_fails: bool = False) -> None:
        self.inside = True
        self.login_fails = login_fails
        self.sent: list[str] = []

    def send(self, line: str) -> str:
        self.sent.append(line)
        return "armed" if line == "arm" else "ok"

    def json(self, line: str) -> dict[str, Any]:
        self.sent.append(line)
        if line == "mem state":
            return {"ok": True, "map": {"id": 5281}} if self.inside else {"ok": False, "error": "noworld: closed"}
        if line.startswith("autologin "):
            return {"ok": True}
        if line == "autologinstatus":
            if self.login_fails:
                return {"ok": True, "running": False, "status": "the character never loaded"}
            self.inside = True
            return {"ok": True, "running": False, "status": "ready"}
        if line == "mem self":
            return {"id": HERO}
        return {"ok": True}


class Bot:
    def __init__(self, link: Link, menu: tuple[str, ...] = ("setting menu", "switch account", "quit")) -> None:
        self.a = link
        self.clock = Clock()
        self.stop_event = threading.Event()
        self.profile_key = "Hero--S1--4242"
        self.menu = menu
        self.opened = False
        self.keys: list[str] = []
        self.lines: list[str] = []
        self.counted: list[bool] = []
        self.logins_after = 0
        self.resumed_at = 0.0
        self.account_wait: Any = None                   # the window's answer, when a test gives one

    def close_dialogs(self) -> None:
        self.opened = False

    def tap_key(self, k: str, ms: int = 60) -> None:
        self.keys.append(k)
        self.opened = True

    def dialog(self) -> dict[str, Any]:
        return {"ok": True, "open": 1 if self.opened else 0}

    def choose(self, pattern: str, row: str | None = None, keys: bool = False) -> dict[str, Any] | None:
        import re
        if any(re.search(pattern, m, re.I) for m in self.menu):
            self.a.inside = False
            return {"text": "switch account"}
        return None

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)

    def let_go(self, k: str | None = None) -> None:
        pass

    def log(self, text: str, speak: bool = False) -> None:
        self.lines.append(text)

    def _count_pause(self, paused: bool) -> None:
        self.counted.append(paused)

    def after_login(self) -> None:
        self.logins_after += 1


@pytest.fixture(autouse=True)
def saved_account(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(logout.settings, "load_profile", returning({"login_email": "hero@example.com"}))
    monkeypatch.setattr(logout.settings, "profile_id", returning(HERO))
    monkeypatch.setattr(logout.settings, "profile_server", returning("S1"))
    monkeypatch.setattr(logout.gamekeys, "option_key", returning("f1"))


def test_a_wait_logs_out_waits_and_comes_back_in() -> None:
    link = Link()
    bot = Bot(link)
    told: list[str] = []
    start = bot.clock.time()
    logout.wait_out(as_bot(bot), 45, "Bob", told.append)
    assert bot.keys == ["f1"]
    assert bot.clock.time() - start >= 45 * 60
    assert "autologin hero@example.com 4242 S1" in link.sent
    assert link.inside and bot.logins_after == 1
    assert bot.counted == [True, False]              # the wait is a pause: nothing in it is the run's
    assert bot.resumed_at >= start + 45 * 60
    assert told == ["Back in after 45 minutes."]
    assert "logged out for 45 minutes, as Bob asked" in bot.lines
    assert [x for x in bot.lines if x.startswith("10 of 45")]       # a line every 10 minutes


def test_no_saved_account_never_logs_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(logout.settings, "load_profile", returning(dict[str, str]()))
    bot = Bot(Link())
    told: list[str] = []
    logout.wait_out(as_bot(bot), 5, "Bob", told.append)
    assert bot.keys == [] and bot.a.inside
    assert told and told[0].startswith("I don't know this character's saved account")


def test_a_menu_without_switch_account_leaves_the_character_in() -> None:
    bot = Bot(Link(), menu=("setting menu", "quit"))
    told: list[str] = []
    logout.wait_out(as_bot(bot), 5, "Bob", told.append)
    assert bot.a.inside and bot.counted == [True, False]
    assert told == ["Couldn't log out: the setting menu has no Switch account"]


def test_a_login_that_keeps_failing_ends_the_run() -> None:
    link = Link(login_fails=True)
    bot = Bot(link)
    with pytest.raises(Stopped, match="Could not log back in"):
        logout.wait_out(as_bot(bot), 1, "Bob", lambda text: None)
    assert sum(1 for x in link.sent if x.startswith("autologin ")) == logout.TRIES


def test_a_server_away_when_the_wait_is_over_is_waited_for() -> None:
    link = Link()
    away = [30]                                      # tries: the five of another failure wouldn't do
    real = link.json

    def json(line: str) -> dict[str, Any]:
        if line == "autologinstatus" and away[0]:
            away[0] -= 1
            return {"ok": True, "running": False, "status": "the server doesn't answer"}
        return real(line)
    link.json = json                                 # type: ignore[method-assign]
    bot = Bot(link)
    told: list[str] = []
    logout.wait_out(as_bot(bot), 5, "Bob", told.append)
    assert link.inside and bot.logins_after == 1
    assert len([x for x in bot.lines if "the server doesn't answer" in x]) == 1


def test_stop_during_the_wait_leaves_the_character_out() -> None:
    link = Link()
    bot = Bot(link)
    bot.stop_event.set()
    with pytest.raises(Stopped, match="stays logged out"):
        logout.wait_out(as_bot(bot), 30, "Bob", lambda text: None)
    assert not link.inside and not any(x.startswith("autologin ") for x in link.sent)


class CutClock(Clock):
    """A clock that cuts the wait short from Uncle Farmer five minutes in."""

    bot: Any = None

    def wait(self, event: Any, timeout: float | None = None) -> bool:
        got = super().wait(event, timeout)
        if (self.bot is not None and self.bot.__dict__.get("wait_cut") is not None     # (not the login after it)
                and self.now >= 1000 + 5 * 60):
            assert logout.cut_short(self.bot)
        return got


def test_the_wait_is_cut_short_from_uncle_farmer() -> None:
    link = Link()
    bot = Bot(link)
    clock = CutClock()
    bot.clock = clock
    clock.bot = bot
    told: list[str] = []
    assert logout.waiting(as_bot(bot)) is None and not logout.cut_short(as_bot(bot))     # not waiting: nothing to cut
    logout.wait_out(as_bot(bot), 45, "Bob", told.append)
    assert clock.now - 1000 < 10 * 60 and link.inside
    assert "the wait was cut short from Uncle Farmer" in bot.lines
    assert told == ["Back in after 5 minutes."]
    assert logout.waiting(as_bot(bot)) is None                                   # over: the button is Pause again


# ---------------------------------------------------------------- the account in use once the wait is over
TAKEN = "Carl is using the same account"
WAITING = "waiting to log back in: " + TAKEN


def account_answers(bot: Bot, *answers: str | None) -> list[tuple[bool, bool, str | None]]:
    """The window's answers, one a look, then the last one for ever. What each look found: has a login been
    asked for, does the character count as logged out for a while, and what it is held by."""
    left = list(answers)
    looks: list[tuple[bool, bool, str | None]] = []

    def look() -> str | None:
        looks.append((any(x.startswith("autologin ") for x in bot.a.sent), logout.waiting(as_bot(bot)) is not None,
                      logout.account_held(as_bot(bot))))
        return left.pop(0) if len(left) > 1 else left[0]
    bot.account_wait = look
    return looks


def test_the_character_stays_out_while_its_account_is_in_use() -> None:
    link = Link()
    bot = Bot(link)
    looks = account_answers(bot, TAKEN, TAKEN, TAKEN, "")
    start = bot.clock.time()
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert link.inside and bot.logins_after == 1 and len(looks) == 4
    assert not any(asked for asked, _waiting, _held in looks)              # nothing sent while it is taken
    assert looks[0] == (False, True, None)              # counted as logged out until it is back in
    assert looks[1:] == [(False, True, TAKEN)] * 3
    assert bot.lines.count(WAITING) == 1                                   # said once
    assert link.sent.count("version") >= 3                                 # the agent keeps the link
    assert bot.clock.time() - start >= 5 * 60 + 3 * logout.ACCOUNT_LOOK
    assert logout.waiting(as_bot(bot)) is None and logout.account_held(as_bot(bot)) is None


def test_a_new_reason_is_said_and_no_answer_changes_nothing() -> None:
    bot = Bot(Link())
    looks = account_answers(bot, TAKEN, None, "Ann is using the same account", None, "")
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert len(looks) == 5 and bot.a.inside
    assert [x for x in bot.lines if x.startswith("waiting to log back in")] == \
        [WAITING, "waiting to log back in: Ann is using the same account"]


def test_an_account_nobody_can_tell_about_is_asked_again_a_few_times_then_logged_in() -> None:
    bot = Bot(Link())
    looks = account_answers(bot, None)
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert len(looks) == 1 + logout.UNTOLD_LOOKS and bot.a.inside and bot.logins_after == 1
    assert not any(x.startswith("waiting to log back in") for x in bot.lines)


def test_a_window_busy_at_first_does_not_log_in_over_the_account() -> None:
    link = Link()
    bot = Bot(link)
    looks = account_answers(bot, None, None, TAKEN, "")
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert link.inside and len(looks) == 4 and WAITING in bot.lines
    assert not any(asked for asked, _waiting, _held in looks)


def test_stop_while_the_window_cannot_tell_leaves_the_character_out() -> None:
    link = Link()
    bot = Bot(link)

    def look() -> None:
        bot.stop_event.set()
    bot.account_wait = look
    with pytest.raises(Stopped, match="stays logged out"):
        logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert not any(x.startswith("autologin ") for x in link.sent) and logout.waiting(as_bot(bot)) is None


def test_the_login_after_the_wait_counts_as_logged_out() -> None:
    """With the account free at once too: nothing else of the account may be logged in meanwhile."""
    link = Link()
    bot = Bot(link)
    seen: list[bool] = []
    real = link.json

    def json(line: str) -> dict[str, Any]:
        if line == "autologinstatus":
            seen.append(logout.waiting(as_bot(bot)) is not None)
        return real(line)
    link.json = json                                 # type: ignore[method-assign]
    account_answers(bot, "")
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert seen == [True] and logout.waiting(as_bot(bot)) is None


def test_logged_back_in_by_hand_meanwhile_no_login_is_made() -> None:
    link = Link()
    bot = Bot(link)
    real = link.json

    def json(line: str) -> dict[str, Any]:
        if line == "mem state" and link.inside:
            return {"ok": True, "self": {"id": HERO}}
        return real(line)
    link.json = json                                 # type: ignore[method-assign]
    looks: list[int] = []

    def look() -> str:
        looks.append(1)
        link.inside = True                           # the player logs it in himself while it is held
        return TAKEN if len(looks) < 2 else ""
    bot.account_wait = look
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert not any(x.startswith("autologin ") for x in link.sent) and bot.logins_after == 1


def test_stop_while_the_account_is_in_use_leaves_the_character_out() -> None:
    link = Link()
    bot = Bot(link)
    looks: list[int] = []

    def look() -> str:
        looks.append(1)
        if len(looks) == 3:
            bot.stop_event.set()
        return TAKEN
    bot.account_wait = look
    with pytest.raises(Stopped, match="stays logged out"):
        logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert not link.inside and not any(x.startswith("autologin ") for x in link.sent)
    assert logout.waiting(as_bot(bot)) is None and logout.account_held(as_bot(bot)) is None


def test_the_account_is_looked_at_before_each_try() -> None:
    link = Link()
    away = [1]
    real = link.json

    def json(line: str) -> dict[str, Any]:
        if line == "autologinstatus" and away[0]:
            away[0] -= 1
            return {"ok": True, "running": False, "status": "the server doesn't answer"}
        return real(line)
    link.json = json                                 # type: ignore[method-assign]
    bot = Bot(link)
    looks = account_answers(bot, "", TAKEN, "")       # taken while the server was away
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert link.inside and len(looks) == 3 and WAITING in bot.lines
    assert sum(1 for x in link.sent if x.startswith("autologin ")) == 2


def test_stop_before_the_character_left_keeps_it_in() -> None:
    link = Link()
    bot = Bot(link)
    bot.wait_cancelled = True                          # type: ignore[attr-defined] - Stop in Uncle Farmer
    bot.stop_event.set()
    with pytest.raises(Stopped, match="^stopped by you$"):
        logout.wait_out(as_bot(bot), 30, "Bob", lambda text: None)
    assert link.inside and bot.keys == [] and bot.counted == [True, False]


def test_stop_while_logging_back_in_is_no_failed_try() -> None:
    link = Link()
    bot = Bot(link)
    real = link.json

    def json(line: str) -> dict[str, Any]:
        if line == "autologinstatus":
            bot.stop_event.set()
            return {"ok": True, "running": True}
        return real(line)
    link.json = json                                 # type: ignore[method-assign]
    # (the agent's login goes on: "stays logged out" would be untrue)
    with pytest.raises(Stopped, match="a login already under way may still bring the character back in"):
        logout.wait_out(as_bot(bot), 1, "Bob", lambda text: None)
    assert not any(x.startswith("logging back in didn't work") for x in bot.lines)


def test_stop_between_two_tries_says_so() -> None:
    link = Link(login_fails=True)
    bot = Bot(link)
    real = bot.log

    def log(text: str, speak: bool = False) -> None:
        if text.startswith("logging back in didn't work"):
            bot.stop_event.set()
        real(text, speak)
    bot.log = log                                    # type: ignore[method-assign]
    with pytest.raises(Stopped, match="stays logged out"):
        logout.wait_out(as_bot(bot), 1, "Bob", lambda text: None)


# ---------------------------------------------------------------- another character played in its window
CARL = {"ok": True, "self": {"id": 77, "name": "Carl"}}
PLAYED = "waiting to log back in: Carl is being played in this window"


def test_the_character_waits_while_another_is_played_in_its_window() -> None:
    # (the five logins failed one after the other over the other character, and the run stopped)
    link = Link()
    bot = Bot(link)
    account_answers(bot, "")                           # another account: the window says it is free
    real = link.json
    played = [20]                                      # looks with Carl in the window once the wait is over
    held: list[tuple[bool, str | None]] = []

    def json(line: str) -> dict[str, Any]:
        if line == "mem state" and "the wait is over: logging back in" in bot.lines and played[0]:
            played[0] -= 1
            held.append((logout.window_held(as_bot(bot)), logout.account_held(as_bot(bot))))
            return CARL
        return real(line)
    link.json = json                                   # type: ignore[method-assign]
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert link.inside and bot.logins_after == 1
    assert sum(1 for x in link.sent if x.startswith("autologin ")) == 1       # none while Carl was there
    assert bot.lines.count(PLAYED) == 1                                       # said once
    assert held[-1] == (True, "Carl is being played in this window")
    assert not logout.window_held(as_bot(bot)) and logout.account_held(as_bot(bot)) is None


def test_someone_getting_into_the_window_during_a_login_costs_no_try() -> None:
    link = Link()
    bot = Bot(link)
    real = link.json
    times = [logout.TRIES + 2]                         # more times than the tries there are
    came: list[bool] = []

    def json(line: str) -> dict[str, Any]:
        if line == "autologinstatus" and times[0]:
            times[0] -= 1
            came.append(True)
            return {"ok": True, "running": False, "status": "another character came in"}
        if line == "mem state" and came:
            came.clear()
            return CARL                                # gone again by the next look
        return real(line)
    link.json = json                                   # type: ignore[method-assign]
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert link.inside and not any(x.startswith("logging back in didn't work") for x in bot.lines)


@pytest.mark.parametrize("running", [True, False])
def test_a_run_s_window_played_by_another_is_the_player_s_as_in_a_pause(running: bool) -> None:
    # (held without limit, the run's muted speech and kept-out Shift, Ctrl and Alt stayed on the player)
    link = Link()
    bot = Bot(link)
    bot.guarding = True                                # type: ignore[attr-defined]
    if not running:
        bot.after_login = None                         # type: ignore[assignment] - a wait with no run
    real, send = link.json, link.send
    played = [3]

    def json(line: str) -> dict[str, Any]:
        if line == "mem state" and "the wait is over: logging back in" in bot.lines and played[0]:
            played[0] -= 1
            return CARL
        return real(line)

    def speech(line: str) -> str:
        got = send(line)
        return "off" if line == "speech" else got
    link.json, link.send = json, speech                # type: ignore[method-assign]
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    handed = [x for x in link.sent if x in ("guardmods off", "speech on")]
    assert handed == (["guardmods off", "speech on"] if running else [])       # once, however long it lasts
    assert link.inside


def test_stop_while_another_is_played_in_the_window_leaves_it_to_them() -> None:
    link = Link()
    bot = Bot(link)
    real = link.json
    looks: list[int] = []

    def json(line: str) -> dict[str, Any]:
        if line == "mem state" and "the wait is over: logging back in" in bot.lines:
            looks.append(1)
            if len(looks) == 3:
                bot.stop_event.set()
            return CARL
        return real(line)
    link.json = json                                   # type: ignore[method-assign]
    with pytest.raises(Stopped, match="stays logged out"):
        logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert not any(x.startswith("autologin ") for x in link.sent)
    assert not logout.window_held(as_bot(bot)) and logout.waiting(as_bot(bot)) is None


def test_another_played_during_the_wait_s_minutes_gets_the_window_then() -> None:
    # (the game silent and the modifiers kept out until the minutes were over)
    link = Link()
    bot = Bot(link)
    bot.guarding = True                                # type: ignore[attr-defined]
    real, send = link.json, link.send
    played = [2]
    during: list[bool] = []

    def json(line: str) -> dict[str, Any]:
        if line == "mem state" and "logged out for 5 minutes, as Bob asked" in bot.lines and played[0]:
            played[0] -= 1
            return CARL
        return real(line)

    def speech(line: str) -> str:
        got = send(line)
        if line == "guardmods off":
            during.append("the wait is over: logging back in" not in bot.lines)
        return "off" if line == "speech" else got
    link.json, link.send = json, speech                # type: ignore[method-assign]
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert during == [True] and link.sent.count("speech on") == 1 and link.inside


OTHER_ACCOUNT = "another saved account is already connecting"
OTHERS = "waiting to log back in: another account is being used in this window"


def other_account(link: Link, bot: Bot, refusals: int) -> list[tuple[bool, str | None]]:
    """The agent refuses the login this many times: another account sits at its characters there."""
    real = link.json
    left = [refusals]
    held: list[tuple[bool, str | None]] = []

    def json(line: str) -> dict[str, Any]:
        if line.startswith("autologin ") and left[0]:
            left[0] -= 1
            held.append((logout.window_held(as_bot(bot)), logout.account_held(as_bot(bot))))
            return {"ok": False, "error": OTHER_ACCOUNT}
        return real(line)
    link.json = json                                   # type: ignore[method-assign]
    return held


def test_another_account_at_its_characters_in_the_window_is_waited_for() -> None:
    link = Link()
    bot = Bot(link)
    account_answers(bot, "")
    held = other_account(link, bot, logout.TRIES + 3)
    start = bot.clock.time()
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert link.inside and bot.logins_after == 1
    assert not any(x.startswith("logging back in didn't work") for x in bot.lines)
    assert bot.lines.count(OTHERS) == 1                                       # said once
    assert held[-1] == (True, "another account is being used in this window")
    assert bot.clock.time() - start >= 5 * 60 + (logout.TRIES + 3) * logout.ACCOUNT_LOOK
    assert not logout.window_held(as_bot(bot)) and logout.account_held(as_bot(bot)) is None


def test_stop_while_another_account_is_in_the_window_leaves_it_to_them() -> None:
    link = Link()
    bot = Bot(link)
    other_account(link, bot, 99)
    real = bot.log

    def log(text: str, speak: bool = False) -> None:
        if text == OTHERS:
            bot.stop_event.set()
        real(text, speak)
    bot.log = log                                      # type: ignore[method-assign]
    with pytest.raises(Stopped, match="stays logged out"):
        logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert not logout.window_held(as_bot(bot)) and logout.account_held(as_bot(bot)) is None


def test_one_of_its_account_played_in_the_window_says_the_window_is_waited_for() -> None:
    link = Link()
    bot = Bot(link)
    account_answers(bot, TAKEN, TAKEN, TAKEN, "")
    real = link.json
    played = [6]
    held: list[bool] = []

    def json(line: str) -> dict[str, Any]:
        if line == "mem state" and "the wait is over: logging back in" in bot.lines and played[0]:
            played[0] -= 1
            held.append(logout.window_held(as_bot(bot)))
            return CARL
        return real(line)
    link.json = json                                   # type: ignore[method-assign]
    logout.wait_out(as_bot(bot), 5, "Bob", lambda text: None)
    assert link.inside and held[1:] and all(held[1:])
    assert not logout.window_held(as_bot(bot))


@pytest.mark.parametrize("rest, want", [("", 30), ("45", 45), ("45 min", 45), ("10minutes", 10), ("0", None),
                                        ("1000", None), ("soon", None)])
def test_the_minutes_asked_for(rest: str, want: int | None) -> None:
    assert logout.minutes_in(rest, 30) == want


def test_wait_is_parsed_with_or_without_minutes() -> None:
    assert messages.parse_command("wait") == ("wait", "")
    assert messages.parse_command("wait 45") == ("wait", "45")


# ---------------------------------------------------------------- the command, and Busy
class FakeRun:
    def __init__(self) -> None:
        self.bot = SimpleNamespace(requests=queue.Queue(), stop_event=threading.Event())
        self.title = "farming"


class Host(HostStub):
    def __init__(self, run: FakeRun | None) -> None:
        self.run = run

    def run_for(self, pid: int) -> RealRun | None:
        return None if self.run is None else as_kind(RealRun, self.run)


CLOCK = Clock()


def messenger(run: FakeRun | None, monkeypatch: pytest.MonkeyPatch, allowed: bool = True) -> messages.Messenger:
    m = messages.Messenger.__new__(messages.Messenger)
    m.host, m.pid, m.outbox = Host(run), 1, collections.deque()
    m.clock = CLOCK
    cfg = dict(messages.DEFAULTS, pm_wait=allowed, pm_wait_minutes=30)
    monkeypatch.setattr(messages, "config", lambda: cfg)
    return m


def answers(m: messages.Messenger) -> list[str]:
    return [x[2] for x in m.outbox]


def test_wait_is_off_unless_ticked(monkeypatch: pytest.MonkeyPatch) -> None:
    m = messenger(FakeRun(), monkeypatch, allowed=False)
    m.command(5, "Bob", "wait", "")
    assert answers(m) == ["That command is turned off in Uncle Farmer's Private messages settings."]


def test_a_number_out_of_range_is_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    m = messenger(FakeRun(), monkeypatch)
    m.command(5, "Bob", "wait", "5000")
    assert answers(m) == ["Send wait and 1 to 999 minutes, for example: wait 45"]


def test_a_running_bot_waits_between_steps_and_other_actions_are_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    run = FakeRun()
    m = messenger(run, monkeypatch)
    waited: list[int] = []
    def wait_out(bot: object, minutes: int, who: str, tell: object) -> None:
        waited.append(minutes)
    monkeypatch.setattr(logout, "wait_out", wait_out)
    m.command(5, "Bob", "wait", "20")
    assert answers(m) == ["Got it: logging out for 20 minutes, then back to farming."]
    m.outbox.clear()
    CLOCK.advance(5 * 60)
    m.command(5, "Bob", "home", "")
    assert answers(m) == ["Busy, one command at a time. Still on: wait (15 min left)."]
    m.outbox.clear()
    monkeypatch.setattr(m, "snap", lambda: None)
    m.command(5, "Bob", "status", "")                # a question is always answered
    assert answers(m) == ["Not logged in."]
    job = run.bot.requests.get_nowait()
    job(run.bot)                                     # the bot does it between two steps
    assert waited == [20] and m.busy is None


class Window(Host):
    """The main window, asked whether the account is free."""

    def __init__(self, run: FakeRun, answer: str) -> None:
        super().__init__(run)
        self.answer = answer
        self.asked: list[tuple[int, str, object]] = []

    def account_wait_for(self, pid: int, profile: str, asking: object) -> tuple[str]:
        self.asked.append((pid, profile, asking))
        return (self.answer,)

    def call(self, fn: Any, *args: Any) -> Any:
        return fn(*args)


@pytest.mark.parametrize("answer", ["", TAKEN])
def test_a_wait_asks_the_window_whether_the_account_is_free(monkeypatch: pytest.MonkeyPatch, answer: str) -> None:
    run = FakeRun()
    run.bot.profile_key = "Hero--S1--4242"
    m = messenger(run, monkeypatch)
    window = m.host = Window(run, answer)
    got: list[str | None] = []

    def wait_out(bot: Any, minutes: int, who: str, tell: object) -> None:
        got.append(bot.account_wait())
    monkeypatch.setattr(logout, "wait_out", wait_out)
    m.command(5, "Bob", "wait", "20")
    m.outbox.clear()
    run.bot.requests.get_nowait()(run.bot)
    assert got == [answer] and window.asked == [(1, "Hero--S1--4242", run.bot)]


def test_a_window_that_gives_no_answer_says_nothing_about_the_account(monkeypatch: pytest.MonkeyPatch) -> None:
    run = FakeRun()
    m = messenger(run, monkeypatch)                    # no account_wait_for at all
    assert m.account_wait(as_bot(run.bot)) is None
    window = m.host = Window(run, "")
    window.call = lambda fn, *args: None               # type: ignore[method-assign] - not in 15 s
    assert m.account_wait(as_bot(run.bot)) is None


def test_an_action_the_run_never_did_is_not_busy_once_the_run_is_over(monkeypatch: pytest.MonkeyPatch) -> None:
    run = FakeRun()
    m = messenger(run, monkeypatch)
    m.command(5, "Bob", "wait", "20")
    assert m.still_on() is not None
    m.host = Host(None)                              # the run ended before its turn came
    assert m.still_on() is None


def test_a_wait_with_a_superscript_digit_gets_the_usage_text(monkeypatch: pytest.MonkeyPatch) -> None:
    m = messenger(FakeRun(), monkeypatch)
    m.command(5, "Bob", "wait", "²")
    assert answers(m) == ["Send wait and 1 to 999 minutes, for example: wait 45"]


def test_a_wait_held_for_its_account_is_not_said_to_have_minutes_left(monkeypatch: pytest.MonkeyPatch) -> None:
    run = FakeRun()
    m = messenger(run, monkeypatch)
    m.command(5, "Bob", "wait", "20")
    CLOCK.advance(30 * 60)                           # long over, and held: not "1 min left" for hours
    run.bot.account_held = TAKEN                     # type: ignore[attr-defined]
    run.bot.waiting_until = 1.0                      # type: ignore[attr-defined]
    assert m.still_on() == "wait (waiting for its account)"
