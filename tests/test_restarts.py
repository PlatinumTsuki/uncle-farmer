# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""The server's restarts: the announcement read once and understood (its words as the game had them),
said in time, no experience card or dungeon just before - and the server waited for while it is away,
announced or not, for as long as it may come back."""

from __future__ import annotations

import contextlib
import datetime as dt
import os
import types
from collections.abc import Callable
from typing import Any, cast

import pytest
from conftest import as_bot, Clock, stand_in
from test_reading import clock as _clock, Read
from test_runner import reconnecting, ReconnectLink

from unclefarmer import paths, settings
from unclefarmer.engine import activities, dungeon, restartnotice as notice, restarts, runner as R, script as S, takeback, xpcard
from unclefarmer.engine.botparts.bag import BagMixin
from unclefarmer.engine.botparts.base import GameLost, PausedUnread, Stopped
from unclefarmer.engine.botparts.farming import FarmingMixin

clock = _clock           # the fixture that moves the bot's clock by hand

CLOSED = {"error": "noworld: the game's connection is closed"}
HERE = {"id": 4242}
TAIL = (" Please do not get married during the hour before the restart. Please also note to plan the usage time of "
        "experience acceleration card as the experience acceleration will be cleared after the reboot. Thank you for "
        "your cooperation.")
NOV = ("We will reboot the server for maintenance at 6:00 am on November 25, Coordinated Universal Time. Players who "
       "have not yet claimed their rewards from the previous top-up event, please hurry up and claim them. The "
       "Thanksgiving festival event is about to begin. After the server restarts, the rewards from the previous "
       "top-up event will no longer be available to claim." + TAIL)
SHORT = ("We will be conducting temporary maintenance on our server network at 16:20 to resolve the ping latency "
         "issues. Players may experience a brief disconnection during this time. Please make sure to prepare "
         "accordingly. Thank you!")
SORRY = ("Dear Players, We sincerely apologize for the inconvenience caused by an unexpected server restart due to an "
         "issue with the underlying runtime environment. Upon detecting the issue, our team immediately investigated "
         "and resolved the environment problem. Thank you for your understanding!")


def utc(*parts: int) -> float:
    y, mo, d, h, mi, s = (*parts, 0, 0, 0)[:6]
    return dt.datetime(y, mo, d, h, mi, s, tzinfo=dt.timezone.utc).timestamp()


ISSUED = utc(2026, 11, 24, 6, 8, 31)
SIX = utc(2026, 11, 25, 6, 0)


# ------------------------------------------------------------------ the words
def test_the_games_own_announcements_are_understood() -> None:
    assert notice.issued_at(" issued at Nov 24, 06:08:31, 2026") == ISSUED
    assert notice.restart_in(NOV, ISSUED) == SIX
    assert notice.restart_in("We will reboot the server for maintenance at 6:00 am on October 21, Coordinated "
                             "Universal Time." + TAIL, utc(2026, 10, 20, 13, 42, 44)) == utc(2026, 10, 21, 6, 0)
    assert notice.restart_in(SHORT, utc(2026, 9, 14, 16, 1, 29)) == utc(2026, 9, 14, 16, 20)


def test_every_month_is_known_whatever_the_windows_language() -> None:
    """The calendar module's month names follow the language wx sets: "Dec" was none in French."""
    for n, name in enumerate(("January", "February", "March", "April", "May", "June", "July", "August", "September",
                              "October", "November", "December"), 1):
        issued = notice.issued_at("issued at %s 14, 06:00:00, 2026" % name[:3])
        assert issued is not None and issued == utc(2026, n, 14, 6)
        assert notice.restart_in("We will reboot the server at 6:00 am on %s 15." % name, issued) == utc(2026, n, 15, 6)
    with open(notice.__file__, encoding="utf-8") as f:
        assert "import calendar" not in f.read()


@pytest.mark.parametrize("text", [
    "at 6:00 am on Nov. 25", "at 6:00 A.M. on November 25", "at 6:00 am UTC on November 25", "at 6:00 am (UTC) on November 25",
    "on November 25 at 6:00 am", "at 6:00 am, November 25", "at 6:00 am on 25 November", "on the 25th of November at 06:00",
    "at 6:00 am on Wednesday, November 25", "at 6:00 am on November 25th, 2026", "at 6 am on November 25",
    "at 14:00 (UTC+8) on November 25", "at 1:00 am UTC-5 on November 25", "at 6:00 am tomorrow"])
def test_other_ways_of_writing_the_same_restart(text: str) -> None:
    assert notice.restart_in("Dear players, we will reboot the server %s. Thank you." % text, ISSUED) == SIX


@pytest.mark.parametrize("text", [
    SORRY, "", "We have fixed the issue. The client will auto-update when you restart it.",
    "Activity time: from 6:00 am on November 25 to December 1.",
    "We will reboot the server for maintenance soon.", "We will reboot the server at 6 or so.",
    "We will reboot the server at 25:00.", "We will reboot the server at 13:00 pm on November 25.",
    "We will reboot the server at 6:00 am on November 31.", "We will reboot the server at 6:00 on Wednesday.",
    "We will reboot the server at 6:00 am next week.", "We will reboot the server at 6:00 on 11/25.",
    "We will reboot the server at 14:00 Beijing time on November 25.", "We will reboot the server at 6:00 am EST on November 25.",
    "We will reboot the server at 6:00 am UTC+40 on November 25.", "We will reboot the server at 6:00 am on June 3.",
    "We apologize for the server restart and will send compensation at 12:00 on November 24.",
    "The maintenance was completed at 6:20 and compensation will be sent.",
    "The maintenance at 6:00 am on November 25 is cancelled and will be announced again.",
])
def test_no_restart_is_made_up(text: str) -> None:
    assert notice.restart_in(text, ISSUED) is None


@pytest.mark.parametrize("text, at", [
    ("The server will restart at 11:30 p.m. on Nov. 24th, UTC.", utc(2026, 11, 24, 23, 30)),
    ("The server will restart at 11:30 p.m. on Nov. 26th, UTC.", utc(2026, 11, 26, 23, 30)),
    ("The server will restart at 12:15 am on November 25, 2026.", utc(2026, 11, 25, 0, 15)),
    ("Maintenance is scheduled for 5:00.", utc(2026, 11, 25, 5, 0)),          # an hour already past: tomorrow's
    ("The server will be shut down at 9:00 on November 26.", utc(2026, 11, 26, 9)),
    ("The maintenance has been postponed from 6:00 am to 9:00 am on November 25.", utc(2026, 11, 25, 9)),
])
def test_other_restarts(text: str, at: float) -> None:
    assert notice.restart_in(text, ISSUED) == at


def test_a_restart_in_january_announced_in_december() -> None:
    assert notice.restart_in("We will reboot the server at 6:00 am on January 1.", utc(2026, 12, 31, 6)) == utc(2027, 1, 1, 6)


def test_what_is_unclear_is_told_apart_from_what_is_none() -> None:
    assert notice.unclear("Maintenance is planned for Wednesday.") and notice.unclear("The server will reboot soon.")
    for text in (SORRY, "We have fixed the issue. The client will auto-update when you restart it.", "Halloween!"):
        assert not notice.unclear(text)
    assert notice.cancels("Hello. Today's server restart is cancelled.") and not notice.cancels(NOV)


@pytest.mark.parametrize("line", ["", "issued at", "issued at Nov 24", "issued at Foo 24, 06:08:31, 2026",
                                  "issued at Nov 31, 06:08:31, 2026", "issued at Nov 24, 26:08:31, 2026"])
def test_a_date_that_is_none(line: str) -> None:
    assert notice.issued_at(line) is None


# ------------------------------------------------------------------ the menu
Cell = dict[str, Any]


def row(text: str, cmd: list[int] | None = None) -> list[Cell]:
    return [{"options": [text], **({"cmd": cmd} if cmd else {})}]


class Game:
    """The notices menu as the game has it: the four lines, the list, a text over the list."""

    def __init__(self, now: float) -> None:
        self.clock = Clock()
        self.clock.now = now
        self.a = self
        self.p: dict[str, Any] = {}
        self.profile_key = settings.character_profile("Hero", 4242, "S1")
        self.agent_version = restarts.AGENT
        self.in_instance = False
        self.lines: list[str] = []
        self.spoken: list[str] = []
        self.texts = {457: NOV, 456: "Hello everyone, we have fixed the issue where hunters...", 452: "old"}
        self.issued = {457: "Nov 24, 06:08:31, 2026", 456: "Nov 05, 03:39:54, 2026", 452: "Oct 29, 06:07:11, 2026"}
        self.stack: list[list[list[Cell]]] = []
        self.opened: list[int] = []
        self.keys = 0
        self.lost_answers = 0              # texts the game never sends
        self.hitting: set[int] = set()
        self.on_open: Callable[[], None] | None = None     # what happens as a text is chosen
        self.chat: list[dict[str, Any]] = []

    def list(self) -> list[list[Cell]]:
        out: list[list[Cell]] = []
        for i, n in enumerate(sorted(self.texts, reverse=True), 1):
            out.append(row("%d;%s..; Press to see the full text" % (i, self.texts[n][:48]), [5, 2, n]))
            out.append(row(" issued at " + self.issued[n]))
        return [*out, row("Next page: 2", [5, 1, 2])]

    def json(self, line: str) -> dict[str, Any]:
        if line == "notices":
            return {"ok": True, "announcement": max(self.texts), "read": 0, "quiet_ms": 45000}
        if line.startswith("chat "):
            since = int(line.split()[1])
            return {"last": len(self.chat), "chat": self.chat[since:]}      # (as the agent: everything it kept)
        raise AssertionError(line)

    def send(self, line: str) -> str:
        _verb, r, c, _sig = line.split()
        cmd: list[int] = self.stack[-1][int(r)][int(c)].get("cmd") or []
        if cmd == [2]:
            self.stack[-1] = self.list()
        elif cmd[:2] == [5, 2]:
            self.opened.append(cmd[2])
            if self.lost_answers:
                self.lost_answers -= 1
            else:
                self.stack.append([*(row(x) for x in self.texts[cmd[2]].split("\n")), [{"options": ["return"], "flags": 256}]])
            if self.on_open is not None:
                self.on_open()
        return "chosen %s %s enter true selected 0" % (r, c)

    def dialog(self) -> dict[str, Any]:
        return {"ok": True, "open": len(self.stack), "top": {"rows": self.stack[-1], "sig": 7} if self.stack else None}

    def key(self, key: str) -> None:
        self.keys += 1
        if key == "esc":
            if self.stack:
                self.stack.pop()
        else:
            self.stack.append([row("battle report", [1, 0, 1]), row("announcement ,new", [2]),
                               row("gang announcement", [3]), row("private message", [4])])

    def close_dialogs(self) -> None:
        self.stack.clear()

    def entry_texts(self, e: Cell) -> list[str]:
        return e["options"]

    def attackers(self) -> set[int]:
        return self.hitting

    def sleep(self, seconds: float) -> None:
        self.clock.now += seconds

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)
        if speak:
            self.spoken.append(line)


@pytest.fixture
def profiles(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(paths, "PROFILES", str(tmp_path))
    return str(tmp_path)


def later(g: Game, seconds: float) -> bool:
    g.clock.now += seconds
    return restarts.look(as_bot(g))


def test_a_new_announcement_is_read_once_and_said_in_time(profiles: str) -> None:
    g = Game(SIX - 3 * 3600)
    assert restarts.look(as_bot(g))
    assert g.opened == [457] and g.stack == []              # not the old ones
    assert restarts.next_at(as_bot(g)) == SIX
    assert len(g.spoken) == 1 and "(in 3 h 0 min)" in g.spoken[0] and restarts.hour(SIX) in g.spoken[0]
    keys = g.keys
    assert not later(g, 10) and not later(g, 60)            # the number hasn't changed: no menu
    assert g.keys == keys
    g.clock.now = SIX - 1801
    later(g, 61)
    g.clock.now = SIX - 301
    later(g, 61)
    later(g, 61)
    assert len(g.spoken) == 3 and "(in 29 min)" in g.spoken[1] and "(in 4 min)" in g.spoken[2]


def test_another_character_of_the_server_knows_it_without_the_menu(profiles: str) -> None:
    restarts.look(as_bot(Game(SIX - 7200)))
    other = Game(SIX - 7000)
    assert not restarts.look(as_bot(other))
    assert other.keys == 0 and restarts.next_at(as_bot(other)) == SIX and len(other.spoken) == 1
    elsewhere = Game(SIX - 7000)
    elsewhere.profile_key = settings.character_profile("Bob", 7, "S2")                    # the other server has its own
    assert restarts.look(as_bot(elsewhere)) and elsewhere.opened == [457]


def test_read_late_everything_is_said_at_once_not_twice(profiles: str) -> None:
    g = Game(utc(2026, 9, 14, 16, 5))
    g.texts, g.issued = {438: SHORT}, {438: "Sep 14, 16:01:29, 2026"}
    restarts.look(as_bot(g))
    later(g, 61)
    assert len(g.spoken) == 1 and "(in 15 min)" in g.spoken[0]
    assert restarts.soon(as_bot(g)) == utc(2026, 9, 14, 16, 20)


def test_never_in_a_dungeon_nor_with_a_monster_on_us(profiles: str) -> None:
    g = Game(SIX - 7200)
    g.in_instance = True
    assert not restarts.look(as_bot(g))
    g.in_instance = False
    g.hitting = {-5}
    assert not later(g, 61) and g.keys == 0
    g.hitting = set()
    assert later(g, restarts.AGAIN) and g.opened == [457]   # only a monster in the way: soon again


def test_a_text_that_never_comes_is_asked_again_then_left(profiles: str) -> None:
    g = Game(SIX - 7200)
    g.lost_answers = 2
    assert restarts.look(as_bot(g)) and g.opened == [457] * 3 and restarts.next_at(as_bot(g)) == SIX
    h = Game(SIX - 7200)
    h.profile_key = settings.character_profile("Bob", 7, "S2")
    h.lost_answers = 99
    for _i in range(6):
        later(h, 61)
        assert h.stack == []
    assert len(h.opened) == restarts.TRIES * restarts.TRIES           # three looks, then no more
    assert [x for x in h.lines if x.startswith("couldn't read the server's announcements")] == [h.lines[-1]]
    assert restarts.known("S2")[0] == 0                               # not noted as read for the others
    h.texts[458], h.issued[458], h.lost_answers = NOV, h.issued[457], 0
    assert later(h, 61) and restarts.next_at(as_bot(h)) == SIX        # a newer one is tried afresh


def test_words_not_understood_go_to_the_log(profiles: str) -> None:
    g = Game(SIX - 7200)
    g.texts[457] = "We will reboot the server for maintenance some time tomorrow."
    restarts.look(as_bot(g))
    assert restarts.next_at(as_bot(g)) is None and len(g.spoken) == 1        # (the player may understand it)
    assert any("wasn't understood: We will reboot" in x for x in g.lines)


def test_a_restart_that_doesnt_come_stops_counting(profiles: str) -> None:
    g = Game(SIX - 600)
    restarts.look(as_bot(g))
    g.clock.now = SIX + restarts.LATE - 1
    assert restarts.soon(as_bot(g)) == SIX
    g.clock.now = SIX + restarts.LATE
    assert restarts.soon(as_bot(g)) is None and restarts.expected(as_bot(g))    # (a cut is still its)
    g.clock.now = SIX + restarts.AFTER + 1
    assert not restarts.expected(as_bot(g))


@pytest.mark.parametrize("content", ["not json", "[1]", '{"S1": 3}', '{"S1": {"seen": "x", "restarts": [4, {"at": "6"}, {"at": true}]}}'])
def test_a_broken_file_is_read_afresh(profiles: str, content: str) -> None:
    with open(os.path.join(profiles, restarts.FILE), "w", encoding="utf-8") as f:
        f.write(content)
    assert restarts.known("S1") == (0, {})
    g = Game(SIX - 7200)
    assert restarts.look(as_bot(g)) and restarts.known("S1") == (457, {457: SIX})


def test_a_monster_coming_meanwhile_closes_it_and_is_no_failed_try(profiles: str) -> None:
    g = Game(SIX - 7200)
    g.lost_answers = 99

    def bitten() -> None:
        g.hitting = {-5}
    g.on_open = bitten
    for _i in range(5):
        g.hitting = set()
        start = g.clock.now
        assert later(g, 61)
        assert g.stack == [] and g.clock.now - start - 61 < 1             # closed at once, not waited out
    g.hitting, g.on_open, g.lost_answers = set(), None, 0
    assert later(g, 61) and restarts.next_at(as_bot(g)) == SIX


def test_another_window_over_the_text_isnt_the_announcement(profiles: str) -> None:
    g = Game(SIX - 7200)

    def invited() -> None:
        if len(g.opened) == 1:
            g.stack.append([row("Bob invites you to the team"), row("accept", [9, 1]), row("refuse", [9, 0])])
    g.on_open = invited
    restarts.look(as_bot(g))
    assert restarts.next_at(as_bot(g)) is None and restarts.known("S1")[0] == 0 and g.stack == []
    assert later(g, 61) and restarts.next_at(as_bot(g)) == SIX


def test_a_greeting_before_it_hides_nothing(profiles: str) -> None:
    g = Game(SIX - 7200)
    g.texts[457] = "Dear Players,\nTo give you a better game experience, we will reboot the server at 6:00 am on November 25."
    restarts.look(as_bot(g))
    assert restarts.next_at(as_bot(g)) == SIX


def test_a_file_that_cant_be_written_forgets_nothing_in_the_run(profiles: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*_a: object, **_k: object) -> None:
        raise OSError("no space")
    monkeypatch.setattr(restarts.jsonio, "save", full)
    g = Game(SIX - 7200)
    restarts.look(as_bot(g))
    keys = g.keys
    later(g, 61)
    assert restarts.next_at(as_bot(g)) == SIX and g.keys == keys


def test_a_file_held_by_another_program_isnt_written_over(profiles: str, monkeypatch: pytest.MonkeyPatch) -> None:
    restarts.keep("S2", 440, {440: SIX}, set(), SIX - 100)

    def held(*_a: object, **_k: object) -> object:
        raise OSError("sharing violation")
    with monkeypatch.context() as m:
        m.setattr(restarts.jsonio, "read", held)
        restarts.keep("S1", 457, {457: SIX}, set(), SIX - 100)
    assert restarts.known("S2") == (440, {440: SIX}) and restarts.known("S1") == (0, {})


def test_a_restart_moved_or_cancelled_later(profiles: str) -> None:
    g = Game(SIX - 7200)
    restarts.look(as_bot(g))
    g.texts[458] = "The server restart has been postponed to 9:00 am on November 25."
    g.issued[458] = "Nov 25, 04:30:00, 2026"
    later(g, 61)
    nine = utc(2026, 11, 25, 9)
    assert restarts.next_at(as_bot(g)) == nine and restarts.known("S1") == (458, {458: nine})
    g.texts[459], g.issued[459] = "The server restart of today is cancelled.", "Nov 25, 04:31:00, 2026"
    later(g, 61)
    assert restarts.next_at(as_bot(g)) is None and restarts.known("S1") == (459, {})
    assert any("cancelled" in x for x in g.spoken)


def test_once_through_the_restart_cards_and_caves_are_on_again(profiles: str) -> None:
    g = Game(SIX - 60)
    restarts.look(as_bot(g))
    g.clock.now = SIX + 240                                 # back after four minutes
    restarts.came_through(as_bot(g))
    assert restarts.soon(as_bot(g)) is None and not restarts.expected(as_bot(g))
    early = Game(SIX - 7200)
    restarts.look(as_bot(early))
    restarts.came_through(as_bot(early))                    # some other cut, hours before it
    assert restarts.next_at(as_bot(early)) == SIX


def test_the_servers_name_is_asked_again_when_it_couldnt_be_read(profiles: str, monkeypatch: pytest.MonkeyPatch) -> None:
    names = ["", "S1"]

    def name(_link: object) -> str:
        return names.pop(0)
    monkeypatch.setattr(restarts, "server_name", name)
    g = Game(SIX - 7200)
    g.profile_key = ""
    assert not restarts.look(as_bot(g)) and later(g, 61) and restarts.next_at(as_bot(g)) == SIX


def test_an_older_agent_opens_nothing(profiles: str) -> None:
    g = Game(SIX - 7200)
    g.agent_version = restarts.AGENT - 1
    assert not restarts.look(as_bot(g)) and g.keys == 0 and restarts.quiet(as_bot(g)) is None


def test_the_games_own_lines_about_the_server_are_kept_never_a_players(profiles: str) -> None:
    g = Game(SIX - 7200)
    g.chat = [{"name": "", "text": "The server is about to restart (said before the run)"}]
    restarts.look(as_bot(g))
    g.chat += [{"name": "Bob", "text": "the server is about to restart lol"},
               {"name": "", "text": "Hero got 6 Yellow pearl"},
               {"name": "", "text": "[Server] The auction is closing soon"},
               {"name": "", "text": "The server is about to restart in 5 minutes"},
               {"name": "", "text": "The server is about to restart in 5 minutes"}]
    later(g, 61)
    said = "the game says: The server is about to restart in 5 minutes"
    assert [x for x in g.lines if x.startswith("the game says")] == [said, said] and g.spoken.count(said) == 1


# ------------------------------------------------------------------ just before
def test_no_experience_card_is_started_just_before(profiles: str) -> None:
    g = Game(SIX - 900)
    restarts.look(as_bot(g))
    st = xpcard.Cards()
    assert not xpcard._use(as_bot(g), st, [2.0])            # (it never gets to the bag: Game has none)
    assert not xpcard._use(as_bot(g), st, [2.0])
    assert len([x for x in g.lines if x.startswith("no experience card started")]) == 1
    assert st.rest_until > g.clock.now


def test_no_cave_is_gone_into_just_before(profiles: str) -> None:
    g = Game(SIX - 900)                                     # a dungeon run never farmed: it looks by itself
    cave = next(iter(dungeon.CAVES))
    assert dungeon.before_restart(as_bot(g), cave) and any("not going into" in x for x in g.spoken)
    early = Game(SIX - 7200)
    assert not dungeon.before_restart(as_bot(early), cave)


# ------------------------------------------------------------------ the server away
class Away(Read):
    """A run whose server goes away and comes back at a time the test gives."""

    def __init__(self, clock: Clock, back_after: float, down: bool = True) -> None:
        super().__init__()
        self.ticks, self.down = clock, down
        self.back_at = clock.now + back_after
        self.tries: list[float] = []
        self.reconnect = self.login
        self.link.answers["mem self"] = CLOSED
        self.paused_results: list[str] = []

        def pause(_bot: object) -> None:
            self.paused_results.append("pause")

        def resume(_bot: object) -> None:
            self.paused_results.append("resume")
        self.tally = cast(Any, types.SimpleNamespace(pause=pause, resume=resume))

    def login(self) -> bool:
        self.tries.append(self.ticks.now)
        if self.ticks.now >= self.back_at:
            self.link.answers["mem self"] = HERE
            self.__dict__["server_down"] = False
            return True
        self.__dict__["server_down"] = self.down
        return False

    def sleep(self, seconds: float) -> None:
        self.ticks.advance(seconds)


def good(r: dict[str, Any]) -> bool:
    return "error" not in r


@pytest.mark.parametrize("minutes", [4, 30, 120])
def test_the_server_is_waited_for_as_long_as_it_takes(clock: Clock, minutes: int) -> None:
    b = Away(clock, minutes * 60)
    start = clock.now
    b.__dict__["xpcard"] = xpcard.Cards(until=9e9)          # what it knew of the card is over
    assert b._read("mem self", good) == HERE
    late = clock.now - start - minutes * 60
    assert 0 <= late <= (11 if minutes < 5 else 61 if minutes <= 30 else 301)
    assert b.spoken[0] == "the server doesn't answer: waiting for it to come back"
    assert b.spoken[-1].startswith("the server is back after") and len(b.spoken) == 2
    assert b.paused_results == ["pause", "resume"] and "xpcard" not in b.__dict__
    assert len(b.tries) < 90


def test_an_announced_restart_is_called_one(clock: Clock) -> None:
    b = Away(clock, 600)
    restarts.state(as_bot(b)).times = {457: clock.now - 5}
    assert b._read("mem self", good) == HERE
    assert b.spoken[0] == "the server is restarting, as announced: waiting for it to come back"


def window_open(b: Away) -> list[tuple[str, int | None]]:
    """A window is up in the game while its connection is lost: the game's message, or the player's own menu.
    The map can still be read all along."""
    noted: list[tuple[str, int | None]] = []

    def note(_d: object, why: str, on_map: int | None = None) -> None:
        noted.append((why, on_map))
        if on_map is None:
            b.map_id()
    b.note_dialog = note                             # type: ignore[method-assign]
    b.link.answers["dialog"] = {"ok": True, "open": 1, "top": {"rows": [[{"text": "setting menu"}]], "row": 0, "col": 0}}
    b.link.answers["mem map"] = {"id": 5361}
    return noted


def test_a_window_open_meanwhile_is_no_return(clock: Clock) -> None:
    b = Away(clock, 1200)                            # (seen live: the player's F1 menu "brought the server back")
    noted = window_open(b)
    assert b._read("mem self", good) == HERE
    assert len([x for x in b.lines if x.startswith("the game shows")]) == 2      # before it is known to be away, then once
    assert noted and len(b.spoken) == 2 and b.paused_results == ["pause", "resume"] and len(b.tries) < 60


def test_the_map_alone_is_no_return(clock: Clock) -> None:
    b = Away(clock, 1200)
    b.link.answers["mem map"] = {"id": 5361}
    away = b.__dict__["outage"] = restarts.Outage(clock.now)
    back = b.__dict__["take_back"] = takeback.TakeBack()
    back.gone(clock.now)
    assert b._map_now() == 5361
    assert b.__dict__["outage"] is away and back.out and back.times == 0


def test_the_reasons_are_said_in_the_players_language(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(restarts, "_", str.upper)
    assert restarts.in_words("the server sent nothing") == "THE SERVER SENT NOTHING"
    assert restarts.in_words("a login by hand is under way") == "A LOGIN BY HAND IS UNDER WAY"
    assert restarts.in_words("noworld: gone") == "noworld: gone"


def test_a_server_that_answers_while_the_login_fails_isnt_waited_for(clock: Clock) -> None:
    b = Away(clock, 9e6, down=False)
    start = clock.now
    with pytest.raises(GameLost) as e:
        b._read("mem self", good)
    assert clock.now - start < 320 and not e.value.refused and b.paused_results == []     # opened again, as before


def test_back_but_the_login_fails_the_game_is_opened_again(clock: Clock) -> None:
    b = Away(clock, 9e6)
    start = clock.now
    real = b.login

    def login() -> bool:
        b.down = clock.now - start < 1200
        return real()
    b.reconnect = login
    with pytest.raises(GameLost) as e:
        b._read("mem self", good)
    assert 1200 + restarts.Outage.ANSWERS <= clock.now - start < 2000
    assert not e.value.refused and "logging in to it fails" in str(e.value)


def test_the_wait_ends_with_the_farming_day_and_after_six_hours(clock: Clock) -> None:
    b = Away(clock, 9e6)
    b.daily_stop_at = clock.now + 3600
    with pytest.raises(GameLost) as e:
        b._read("mem self", good)
    assert e.value.refused and "day's farming is over" in str(e.value)
    c, start = Away(clock, 9e6), clock.now
    with pytest.raises(GameLost) as e:
        c._read("mem self", good)
    assert e.value.refused and restarts.Outage.MOST <= clock.now - start < restarts.Outage.MOST + 600


def test_a_moments_cut_on_the_way_home_after_the_days_end_is_got_over(clock: Clock) -> None:
    b = Away(clock, 20)
    b.daily_stop_at, b.daily_done = clock.now - 60, True
    assert b._read("mem self", good) == HERE


def test_back_again_a_walk_plans_again_and_the_clocks_start_afresh(clock: Clock) -> None:
    b = Away(clock, 1200)
    moves = b.pause_moves
    b._read("mem self", good)
    assert b.resumed_at == clock.now and b.pause_moves == moves + 1 and b._snap_at == 0.0


def test_another_error_while_the_server_is_away_isnt_waited_on_for_ever(clock: Clock) -> None:
    b = Away(clock, 9e6)
    real = b.login

    def login() -> bool:
        done = real()
        if len(b.tries) == 3:
            b.link.answers["mem self"] = {"error": "failed: NullPointerException"}
        return done
    b.reconnect = login
    start = clock.now
    with pytest.raises(Stopped):
        b._read("mem self", good)
    assert clock.now - start < 120


def test_a_lost_character_with_the_connection_up_is_no_outage(clock: Clock) -> None:
    b = Away(clock, 9e6, down=False)                        # an announced restart was 50 minutes ago
    restarts.state(as_bot(b)).times = {457: clock.now - 3000}
    b.link.answers["mem self"] = {"error": "noplayer: id 4242 not in the entity map"}
    start = clock.now
    with pytest.raises(GameLost):
        b._read("mem self", good)
    assert clock.now - start < 70 and b.spoken == []


def test_a_game_too_old_after_the_maintenance_is_opened_again(clock: Clock) -> None:
    b = Away(clock, 9e6)
    b.agent_version = takeback.AGENT_KICKED
    b.link.answers["kicked"] = {"ok": True, "code": takeback.TOO_OLD}
    with pytest.raises(GameLost) as e:
        b._read("mem self", good)
    assert b.tries == [] and not e.value.refused and e.value.connection


# ------------------------------------------------------------------ the login's own words
@pytest.mark.parametrize("status, down", [
    ("the server doesn't answer", True), ("the server sent nothing", True), ("waiting in the server's queue", True),
    ("saved-account login could not start", False), ("character selection could not start", False),
    ("timed out loading character", False), ("character is not in the account picker", False)])
def test_a_failed_login_tells_whether_the_server_answered(monkeypatch: pytest.MonkeyPatch, status: str, down: bool) -> None:
    run, _lines = reconnecting(monkeypatch, ReconnectLink(status=status))
    bot = types.SimpleNamespace()
    assert run._reconnect_saved_character(as_bot(bot), R.AGENT_RECONNECT) is False
    assert bot.server_down is down


def carried_on(monkeypatch: pytest.MonkeyPatch, fails: list[str]) -> tuple[R.Run, list[str], list[float]]:
    run, lines = reconnecting(monkeypatch, ReconnectLink())
    run.resume_row = {"item": "plan:Night"}
    now = [SIX]
    waits: list[float] = []

    def wait(seconds: float) -> bool:
        waits.append(seconds)
        now[0] += seconds
        return False

    def once(_link: object, _agent: int) -> None:
        if fails:
            raise Stopped(fails.pop(0))
    monkeypatch.setattr(R.time, "time", lambda: now[0])
    monkeypatch.setattr(run.stop_event, "wait", wait)
    monkeypatch.setattr(run, "_login_once", once)

    def no_day_end(_app: object) -> tuple[None, None]:
        return None, None
    monkeypatch.setattr(R.daily, "plan", no_day_end)
    return run, lines, waits


def test_a_game_opened_again_waits_for_the_server_too(monkeypatch: pytest.MonkeyPatch) -> None:
    run, lines, waits = carried_on(monkeypatch, ["timed out waiting for character picker"] * 40)
    run._login_saved_character(ReconnectLink(), R.AGENT_LOGIN)          # type: ignore[arg-type]
    assert len(waits) == 40 and waits[0] == 10 and waits[-1] == 60
    assert len([x for x in lines if "waiting for it to come back" in x]) == 1


def test_the_agent_is_asked_something_all_through_a_long_wait() -> None:
    class Link(ReconnectLink):
        quiet = 0.0
        longest = 0.0

        def send(self, line: str) -> str:
            self.longest, self.quiet = max(self.longest, self.quiet), 0.0
            return "ok"
    link, waited = Link(), [0.0]

    def wait(seconds: float) -> bool:
        waited[0] += seconds
        link.quiet += seconds
        return False
    assert restarts.sit(300, wait, link) is False           # (the agent drops a link quiet for 120 s)
    assert waited[0] == 300 and link.longest <= 60

    def stopped(_seconds: float) -> bool:
        return True
    assert restarts.sit(300, stopped, link) is True and waited[0] == 300


@pytest.mark.parametrize("day_left, public, says", [
    (None, True, "in 6 hours"), (3600.0, True, "day's farming is over"), (3600.0, False, "in 6 hours")])
def test_a_wait_that_ends_for_good_opens_no_other_game(monkeypatch: pytest.MonkeyPatch, day_left: float | None,
                                                       public: bool, says: str) -> None:
    run, _lines, waits = carried_on(monkeypatch, ["the server doesn't answer"] * 900)
    end = None if day_left is None else dt.datetime.fromtimestamp(SIX + day_left)

    def day(_app: object) -> tuple[dt.datetime | None, None]:
        return end, None
    monkeypatch.setattr(R.daily, "plan", day)
    monkeypatch.setattr(run, "_farms_in_public", lambda: public)
    with pytest.raises(Stopped) as e:
        run._login_saved_character(ReconnectLink(), R.AGENT_LOGIN)          # type: ignore[arg-type]
    assert says in str(e.value) and run.login_refused
    assert sum(waits) <= (3600 if "day" in says else restarts.Outage.MOST + 300)


def test_a_first_start_or_another_failure_doesnt_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    run, _lines, waits = carried_on(monkeypatch, ["character is not in the account picker"])
    with pytest.raises(Stopped):
        run._login_saved_character(ReconnectLink(), R.AGENT_LOGIN)      # type: ignore[arg-type]
    run, _lines, waits = carried_on(monkeypatch, ["saved-account connection failed"])
    run.resume_row = None                                               # started by the player: told at once
    with pytest.raises(Stopped):
        run._login_saved_character(ReconnectLink(), R.AGENT_LOGIN)      # type: ignore[arg-type]
    # the chain's new try of a row, given the place of its lost run: no game was opened for it
    run, _lines, waits = carried_on(monkeypatch, ["the server doesn't answer"])
    run.place_only = True
    with pytest.raises(Stopped):
        run._login_saved_character(ReconnectLink(), R.AGENT_LOGIN)      # type: ignore[arg-type]
    assert waits == []


# ------------------------------------------------------------------ the chat's lines (seen 2026-12-11)
DEC11 = utc(2026, 12, 11, 6, 0)
LONG = "We will reboot the server for maintenance at 6:00 am on Dec 11, Coordinated Universal Time." + TAIL
FOUR = ("The server will be restarted at 6:00 am UTC. Please do not perform important operations before restarting to "
        "avoid losing items.")
DOWN = "The server is about to shut down"


def test_the_chats_lines_as_the_game_had_them() -> None:
    """An hour, four minutes and seconds before the cut, with no player's name."""
    assert notice.restart_in(LONG, utc(2026, 12, 11, 4, 56, 59), restarts.CHAT_NEAR) == DEC11
    assert notice.restart_in(FOUR, utc(2026, 12, 11, 5, 56, 3), restarts.CHAT_NEAR) == DEC11
    assert notice.shutting_down(DOWN)
    assert not notice.shutting_down(LONG) and not notice.shutting_down(FOUR) and notice.restart_in(DOWN, DEC11) is None


def test_an_hour_read_after_it_isnt_tomorrows() -> None:
    """The menu's rule (an hour gone by is the next day's) would make a line read late tell of tomorrow."""
    assert notice.restart_in(FOUR, DEC11 + 30, restarts.CHAT_NEAR) is None
    assert notice.restart_in(FOUR, DEC11 + 30) == DEC11 + 86400
    assert notice.restart_in(LONG, DEC11 - 30 * 3600, restarts.CHAT_NEAR) == DEC11       # a date: no limit


@pytest.mark.parametrize("text", ["The server is about to restart", "The server is now restarting",
                                  "Server is shutting down now!", "The servers are about to be shut down.",
                                  "The server will be restarted now.", "The server is shutting down."])
def test_other_ways_of_saying_it_is_now(text: str) -> None:
    assert notice.shutting_down(text)


@pytest.mark.parametrize("text", [
    SORRY, NOV, "The server is shutting down at 6:00 am.", "The server will shut down at 6:00 am UTC.",
    "We apologize: the server is about to restart after the compensation.", "The event is about to begin",
    "Hero got 6 Yellow pearl", "The server is shutting down tomorrow.", "The server has now restarted",
    "The server is now restarted, thank you for your patience.", "The server is restarting soon.",
    "The server is restarting for maintenance on Thursday.", "The server is rebooting tonight for maintenance.",
    "The server is shutting down for maintenance tomorrow", "The server has been restarted now.",
    "The server has restarted now, thanks for waiting", "Server restarted now! Have fun"])
def test_not_now(text: str) -> None:
    assert not notice.shutting_down(text)


def heard(g: Game, *lines: tuple[str, str, float]) -> None:
    """Lines of the chat (name, text, seconds ago), then a look ten seconds on."""
    g.chat += [{"name": name, "text": text, "age_ms": int(ago * 1000)} for name, text, ago in lines]
    later(g, restarts.HEAR_EVERY)


def chat_game(now: float) -> Game:
    """A run with no announcement of this restart in the menu: only the chat tells of it."""
    g = Game(now)
    g.texts, g.issued = {452: "old"}, {452: "Oct 29, 06:07:11, 2026"}
    restarts.look(as_bot(g))
    return g


def test_the_time_is_heard_in_the_chat_never_from_a_player(profiles: str) -> None:
    g = chat_game(DEC11 - 600)
    b = as_bot(g)
    heard(g, ("Bob", "Transmision;" + FOUR, 1))                            # a player copied it (seen, 5 s after)
    assert restarts.next_at(b) is None
    heard(g, ("", FOUR, 120))                                              # read two minutes late
    assert restarts.next_at(b) == DEC11 and restarts.soon(b) == DEC11
    assert any(x.startswith("the server restarts at %s" % restarts.hour(DEC11)) for x in g.spoken)
    assert restarts.holding(b) is None                                     # (ten minutes before)
    g.clock.now = DEC11 - restarts.HOLD
    assert restarts.holding(b) == DEC11


def test_the_same_restart_from_the_menu_and_the_chat_is_said_once(profiles: str) -> None:
    g = Game(DEC11 - 3 * 3600)
    g.texts, g.issued = {460: LONG}, {460: "Dec 10, 06:08:31, 2026"}
    restarts.look(as_bot(g))
    heard(g, ("", LONG, 0))
    assert restarts.next_at(as_bot(g)) == DEC11
    assert len([x for x in g.spoken if x.startswith("the server restarts at")]) == 1


def test_about_to_shut_down_is_the_restart_now_even_unannounced(profiles: str) -> None:
    g = chat_game(DEC11 + 8)
    b = as_bot(g)
    assert not restarts.expected(b)
    heard(g, ("", DOWN, 2))
    assert restarts.expected(b) and restarts.holding(b) is not None and restarts.soon(b) is not None
    g.clock.now += restarts.LATE                                           # ... and no cut came
    assert restarts.holding(b) is None and restarts.next_at(b) is None


def test_the_lines_from_before_the_run_tell_the_time_not_the_log(profiles: str) -> None:
    g = Game(DEC11 - 200)
    g.texts, g.issued = {452: "old"}, {452: "Oct 29, 06:07:11, 2026"}
    g.chat = [{"name": "", "text": FOUR, "age_ms": 60000}]
    restarts.look(as_bot(g))
    assert restarts.next_at(as_bot(g)) == DEC11
    assert not any(x.startswith("the game says") for x in g.lines)


def test_the_lines_of_a_restart_come_and_gone_say_nothing(profiles: str) -> None:
    g = Game(DEC11 + 3600)
    g.texts, g.issued = {452: "old"}, {452: "Oct 29, 06:07:11, 2026"}
    g.chat = [{"name": "", "text": LONG, "age_ms": 7_000_000}, {"name": "", "text": DOWN, "age_ms": 3_590_000}]
    restarts.look(as_bot(g))
    assert not restarts.state(as_bot(g)).heard_at and not restarts.expected(as_bot(g))


def test_a_run_started_just_after_the_restart_waits_for_nothing(profiles: str) -> None:
    """The agent keeps the chat through the restart, and the file keeps its time: a run started at 06:04
    (Stop and Start, a tool, a run carried on) can read the game, so the restart has come and gone."""
    restarts.keep("S1", 460, {460: DEC11}, set(), DEC11 - 7200)
    g = Game(DEC11 + 240)
    g.texts, g.issued = {460: LONG}, {460: "Dec 10, 06:08:31, 2026"}
    g.chat = [{"name": "", "text": FOUR, "age_ms": 241_000}, {"name": "", "text": DOWN, "age_ms": 232_000}]
    b = as_bot(g)
    restarts.look(b)
    assert restarts.holding(b) is None and restarts.next_at(b) is None and not restarts.expected(b)
    restarts.put_off(b)
    assert not any("restarts at" in x for x in g.spoken)


def test_the_last_line_read_only_after_a_short_restart_says_nothing(profiles: str) -> None:
    g = chat_game(DEC11 - 100)
    heard(g, ("", FOUR, 0))
    g.clock.now = DEC11 + 290                                              # back after five minutes ...
    restarts.came_through(as_bot(g), DEC11 + 10)
    heard(g, ("", DOWN, 290))                                              # ... and the last line read only now
    assert restarts.holding(as_bot(g)) is None and not restarts.expected(as_bot(g))


def test_a_moments_cut_minutes_before_isnt_the_restart() -> None:
    """The player's internet, or a character taken back from elsewhere, minutes before: the restart is still
    to come and still held for. Only a cut that began near its time, lasted and ended after it was it."""
    h = holding(DEC11 - 240)
    b = as_bot(h)
    restarts.came_through(b, DEC11 - 250)                                  # ten seconds
    restarts.came_through(b, DEC11 - 290)                                  # 140 s from 5:55:10, back before 6:00
    restarts.came_through(b, DEC11 - 600)                                  # taken back after six minutes
    h.clock.now = DEC11 + 30
    restarts.came_through(b, DEC11 + 10)                                   # 20 s around the time: a moment's
    assert restarts.holding(b) == DEC11
    h.clock.now = DEC11 + 500
    restarts.came_through(b, DEC11 - 120)                                  # began a little early, back after
    assert restarts.holding(b) is None


def test_about_to_shut_down_doesnt_say_the_restart_twice() -> None:
    h = holding(DEC11 - 60)
    b = as_bot(h)
    restarts.put_off(b)
    restarts.state(b).now_at = {DEC11 - 6}                                 # "about to shut down", 6 s early
    assert restarts.holding(b) == DEC11 - 6 and restarts.put_off(b)
    assert h.spoken == ["the server restarts at %s: no trip to town until it is back" % restarts.hour(DEC11)]


def test_a_restart_moved_in_the_chat(profiles: str) -> None:
    g = chat_game(DEC11 - 1200)
    heard(g, ("", FOUR, 0))
    heard(g, ("", "The server maintenance has been postponed to 8:00 am UTC.", 0))
    assert restarts.next_at(as_bot(g)) == DEC11 + 7200


def test_a_restart_from_the_menu_cancelled_in_the_chat(profiles: str) -> None:
    g = Game(DEC11 - 3 * 3600)
    g.texts, g.issued = {460: LONG}, {460: "Dec 10, 06:08:31, 2026"}
    restarts.look(as_bot(g))
    assert restarts.next_at(as_bot(g)) == DEC11
    heard(g, ("", "The server restart at 6:00 am UTC has been cancelled.", 0))
    later(g, restarts.LOOK_EVERY)                                          # (the file still has it)
    assert restarts.next_at(as_bot(g)) is None
    assert "the server's restart is cancelled, the game says" in g.spoken


def test_a_cancel_said_before_a_cut_and_read_after_it_still_counts(profiles: str) -> None:
    g = chat_game(DEC11 - 1200)
    heard(g, ("", FOUR, 0))
    restarts.came_through(as_bot(g), g.clock.now - 5)                     # the player's internet, a moment
    heard(g, ("", "The server restart at 6:00 am UTC has been cancelled.", 20))
    assert restarts.next_at(as_bot(g)) is None


def test_a_cancel_from_before_the_run_finds_the_files_time(profiles: str) -> None:
    """The first look reads the file before the chat: a cancel line from before the run finds the time."""
    restarts.keep("S1", 460, {460: DEC11}, set(), DEC11 - 7200)
    g = Game(DEC11 - 1200)
    g.texts, g.issued = {460: LONG}, {460: "Dec 10, 06:08:31, 2026"}
    g.chat = [{"name": "", "text": "The server restart at 6:00 am UTC has been cancelled.", "age_ms": 60_000}]
    restarts.look(as_bot(g))
    assert restarts.next_at(as_bot(g)) is None


def test_a_restart_cancelled_then_announced_again_by_another_character(profiles: str) -> None:
    restarts.keep("S1", 460, {460: DEC11}, set(), DEC11 - 7200)
    g = Game(DEC11 - 3 * 3600)
    g.texts, g.issued = {460: LONG}, {460: "Dec 10, 06:08:31, 2026"}
    restarts.look(as_bot(g))
    heard(g, ("", "The server restart at 6:00 am UTC has been cancelled.", 0))
    assert restarts.next_at(as_bot(g)) is None
    restarts.keep("S1", 461, {461: DEC11}, set(), g.clock.now)            # another character read a new one
    g.texts[461], g.issued[461] = LONG, "Dec 11, 04:00:00, 2026"
    later(g, restarts.LOOK_EVERY)
    assert restarts.next_at(as_bot(g)) == DEC11


def test_a_chat_answer_that_isnt_one_is_nothing() -> None:
    from unclefarmer.engine import teamlead
    answer: object = "busy"

    def json(_line: str) -> object:
        return answer
    odd = types.SimpleNamespace(a=types.SimpleNamespace(json=json))
    assert teamlead.game_chat_aged(as_bot(odd), 7) == (7, [])
    answer = {"last": 9, "chat": [None, {"name": "", "text": "x", "age_ms": "?"}]}
    assert teamlead.game_chat_aged(as_bot(odd), 7) == (9, [("x", 0.0)])


def test_a_game_opened_again_counts_its_lines_from_nothing(profiles: str) -> None:
    g = chat_game(DEC11 - 600)
    heard(g, *[("Bob", "hello %d" % n, 0) for n in range(5)])
    g.chat = [{"name": "", "text": FOUR, "age_ms": 0}]                     # the new game's agent: one line so far
    later(g, restarts.HEAR_EVERY)
    assert restarts.next_at(as_bot(g)) == DEC11


def test_a_restart_cancelled_in_the_chat(profiles: str) -> None:
    g = chat_game(DEC11 - 1200)
    heard(g, ("", FOUR, 0))
    heard(g, ("", "The server restart at 6:00 am UTC has been cancelled.", 0))
    assert restarts.next_at(as_bot(g)) is None
    assert "the server's restart is cancelled, the game says" in g.spoken


# ------------------------------------------------------------------ the important operations
class Hold:
    """A character about to sell: the server goes away at cut_at, the reading waits for it (snap) and
    it is back at back_at."""

    def __init__(self, now: float, cut_at: float | None = None, back_at: float = 0.0) -> None:
        self.clock = Clock(now)
        self.a = self
        self.p: dict[str, Any] = {}
        self.cut_at, self.back_at = cut_at, back_at
        self.stop_at: float | None = None
        self.lines: list[str] = []
        self.spoken: list[str] = []
        self.snaps = 0
        self.hitting: set[int] = set()
        self.fought = 0

    def json(self, line: str) -> dict[str, Any]:
        assert line.startswith("chat ")
        return {"last": 0, "chat": []}

    def snap(self) -> dict[str, Any]:
        self.snaps += 1
        if self.cut_at is not None and self.clock.now >= self.cut_at:
            self.cut_at = None
            self.clock.now = self.back_at
            restarts.came_through(as_bot(self))
        return {}

    def attackers(self) -> set[int]:
        return self.hitting

    def fight_back(self) -> None:
        self.fought += 1
        self.hitting = set()

    def sleep(self, seconds: float) -> None:
        if self.stop_at is not None and self.clock.now >= self.stop_at:
            raise Stopped("Stop")
        self.clock.now += seconds

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)
        if speak:
            self.spoken.append(line)


def holding(now: float, cut_at: float | None = None, back_at: float = 0.0) -> Hold:
    h = Hold(now, cut_at, back_at)
    restarts.state(as_bot(h)).heard_at = {DEC11}
    return h


def test_a_sale_waits_for_the_restart_and_goes_on_once_the_server_is_back() -> None:
    h = holding(DEC11 - 120, cut_at=DEC11 + 10, back_at=DEC11 + 1060)
    restarts.hold(as_bot(h), "selling shards")
    assert h.clock.now >= DEC11 + 1060
    assert h.spoken == ["the server restarts at %s: selling shards waits until it is back" % restarts.hour(DEC11)]
    assert h.lines[-1] == "the server is back: selling shards goes on"


def test_nothing_waits_when_no_restart_is_due_within_minutes() -> None:
    for h in (holding(DEC11 - restarts.HOLD - 60), Hold(DEC11)):
        restarts.hold(as_bot(h), "selling shards")
        assert h.snaps == 0 and h.lines == []
    late = holding(DEC11 + restarts.LATE + 1)                              # it never came: long over
    assert restarts.holding(as_bot(late)) is None


def test_a_restart_that_doesnt_come_is_waited_for_no_longer() -> None:
    h = holding(DEC11 - 60)
    restarts.hold(as_bot(h), "storing items")
    assert DEC11 + restarts.LATE <= h.clock.now <= DEC11 + restarts.LATE + restarts.HOLD_STEP
    assert h.lines[-1] == "the server didn't restart: storing items goes on"


def test_a_monster_meanwhile_is_fought_and_stop_ends_the_wait() -> None:
    h = holding(DEC11 - 100)
    h.hitting = {7}
    h.stop_at = DEC11 - 50
    with pytest.raises(Stopped):
        restarts.hold(as_bot(h), "selling shards")
    assert h.fought == 1 and h.clock.now < DEC11


def test_the_farms_town_trips_wait_said_once() -> None:
    h = holding(DEC11 - 100)
    b = as_bot(h)
    assert restarts.put_off(b) and restarts.put_off(b)
    assert h.spoken == ["the server restarts at %s: no trip to town until it is back" % restarts.hour(DEC11)]
    assert not restarts.put_off(as_bot(holding(DEC11 - restarts.HOLD - 1)))


class Farm(Hold):
    in_instance = False
    on_farm_run = True
    walk_only = False
    restock_looked = 0.0
    away_reason: str | None = "the bag trip"

    def restock_now(self, start: bool = False) -> bool:
        raise AssertionError("went to town just before the restart")

    def timed(self, _phase: str) -> contextlib.nullcontext[None]:
        return contextlib.nullcontext()

    def travel(self, _map_id: int) -> None:
        pass

    def set_modes(self) -> None:
        pass


def test_no_restock_trip_just_before_the_restart() -> None:
    f = Farm(DEC11 - 100)
    restarts.state(as_bot(f)).heard_at = {DEC11}
    f.p["restock_check_every"] = 30
    assert FarmingMixin._restock_check(as_bot(f), 5361, f.clock.now - 31) == f.clock.now
    FarmingMixin.restock_on_the_way(as_bot(f))
    assert f.spoken == ["the server restarts at %s: no trip to town until it is back" % restarts.hour(DEC11)]


def test_no_restock_back_in_town_nor_arnebia_share_just_before_the_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import chores, teamlead
    f = Farm(DEC11 - 100)
    restarts.state(as_bot(f)).heard_at = {DEC11}
    monkeypatch.setattr(teamlead, "after_trip", stand_in(teamlead.after_trip, lambda b: None))
    assert FarmingMixin._off_map(as_bot(f), 5361) is False                 # back from the bag trip: no restock
    monkeypatch.setattr(chores, "trip_due", stand_in(chores.trip_due, lambda b: True))
    assert FarmingMixin.share_trip(as_bot(f), 5361) is False                # the secret room waits too


def test_no_bag_trip_just_before_the_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_bag import Bot as BagBot
    from unclefarmer.engine import town
    b = BagBot()
    b.__dict__["clock"] = Clock(DEC11 - 100)
    restarts.state(as_bot(b)).heard_at = {DEC11}
    b.p.update(when_bag_full="trip", bag_full_at=50)
    b._sheet_queue = [{"load": 100, "maxload": 100}, {"load": 100, "maxload": 100}]
    b.throw_by_rules = lambda: False

    def trip(_b: Any) -> int:
        raise AssertionError("went to sell just before the restart")
    monkeypatch.setattr(town, "unload", trip)
    assert BagMixin.bag_check(cast(Any, b)) is False


def test_the_jobs_that_move_things_wait_never_a_check_or_a_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    held: list[str] = []
    monkeypatch.setattr(restarts, "hold", stand_in(restarts.hold, lambda b, job: held.append(job)))
    ran: list[bool] = []
    job = activities.Activity("x_sell", "selling shards", lambda _b, check, _o: ran.append(check), farms=True)
    monkeypatch.setitem(activities.BY_KEY, "x_sell", job)
    activities.run(as_bot(Hold(DEC11)), "x_sell")
    activities.run(as_bot(Hold(DEC11)), "x_sell", check=True)
    assert held == ["selling shards"] and ran == [False, True]
    by = activities.BY_KEY
    assert all(by[k].holds for k in ("sell_shards", "store_items", "restock", "gem_breaker", "chores", "buy_collection",
                                     "sell_collection", "gather", "craft_equipment"))
    assert not any(by[k].holds for k in ("update_shard_prices", "lose_xp", "dungeon", "bounties", "construction_scan"))


def node(kind: str, **opts: Any) -> S.Node:
    n = S.Node(kind, 1)
    n.opts = dict(opts)
    return n


def test_the_script_commands_that_move_things_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    assert S.Runner._holds(node("sell", item="Pelt", count=2)) == "selling"
    assert S.Runner._holds(node("market", what="buy")) == "buying at the market"
    assert S.Runner._holds(node("transfer", what="give")) == "the Arnebia transfer"
    assert S.Runner._holds(node("market", what="scan")) is None
    assert S.Runner._holds(node("market", what="buy", check=True)) is None
    assert S.Runner._holds(node("travel")) is None
    held: list[str] = []
    sold: list[str] = []
    monkeypatch.setattr(restarts, "hold", stand_in(restarts.hold, lambda b, job: held.append(job)))
    monkeypatch.setattr(S.town, "sell", stand_in(S.town.sell, lambda b, item, n=None: sold.append(item) or n))
    run = S.Runner.__new__(S.Runner)
    run.bot = as_bot(Hold(DEC11))
    run.step(node("sell", item="Pelt", count=2))
    assert held == ["selling"] and sold == ["Pelt"]


def test_monsters_written_off_as_the_server_went_away_are_fought_again(clock: Clock) -> None:
    """Nothing took damage once the server had stopped answering (seen: a Flaming Wolf, seconds before)."""
    b = Away(clock, 600)
    just, long_ago = (5241, "flaming wolf"), (5241, "duck")
    b.__dict__["skip_names"] = {just: clock.now - 30 + 1800, long_ago: clock.now - 900 + 1800}
    assert b._read("mem self", good) == HERE
    assert list(b.__dict__["skip_names"]) == [long_ago]
    assert any(x.startswith("tried again: flaming wolf") for x in b.lines)


def test_the_write_offs_count_from_when_the_connection_was_found_closed(clock: Clock) -> None:
    """The outage begins only after a first login that failed, which may take two minutes on a server
    that doesn't answer: a write-off just before the cut counts from the cut itself."""
    b = Away(clock, 600)
    b.__dict__["lost_at"] = clock.now - 150                                # found closed 150 s before the outage
    wolf = (5241, "flaming wolf")
    b.__dict__["skip_names"] = {wolf: clock.now - 200 + 1800}
    assert b._read("mem self", good) == HERE
    assert b.__dict__["skip_names"] == {} and "lost_at" not in b.__dict__


def test_logged_back_in_with_no_outage_counts_the_cut_from_when_it_was_found(clock: Clock) -> None:
    """A restart whose logins failed with no word of the server being away (no Outage): the cut is
    judged from when the connection was found closed - a long one around the time was it, a moment's not."""
    b = Away(clock, 0)
    restarts.state(as_bot(b)).heard_at = {clock.now - 400}
    b.__dict__["lost_at"] = clock.now - 10
    b._server_back()
    assert restarts.holding(as_bot(b)) == clock.now - 400 and "lost_at" not in b.__dict__
    b.__dict__["lost_at"] = clock.now - 420
    b._server_back()
    assert restarts.holding(as_bot(b)) is None


def test_a_paused_read_marks_no_lost_connection(clock: Clock) -> None:
    b = Away(clock, 600)
    b._once = "pause"
    with pytest.raises(PausedUnread):
        b._read("mem self", good)
    assert "lost_at" not in b.__dict__
