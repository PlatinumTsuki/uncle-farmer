"""Automatic replies to strangers: never two to one person within 20 seconds, and two bots answering
each other always come to an end."""
from __future__ import annotations

import types
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import messages
from conftest import Clock, stand_in
from test_messages_extra import FakeHost, FakeLink, default_cfg


@pytest.fixture(autouse=True)
def _lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(messages, "REPLIES_FILE", str(tmp_path / "replies.txt"))
    monkeypatch.setattr(messages, "GOODBYES_FILE", str(tmp_path / "goodbyes.txt"))
    monkeypatch.setattr(messages, "replies", stand_in(messages.replies, lambda: ["away"]))
    monkeypatch.setattr(messages, "goodbyes", stand_in(messages.goodbyes, lambda: ["bye"]))


def cfg(quiet: int = 60, delay: tuple[int, int] = (0, 0), most: int = 4) -> dict[str, Any]:
    return default_cfg(pm_replies="always", pm_quiet_minutes=quiet, pm_delay=list(delay), pm_max_replies=most)


def test_reply_delay_reads_the_two_ends() -> None:
    assert messages.reply_delay({"pm_delay": [2, 6]}) == (2, 6)
    assert messages.reply_delay({"pm_delay": [5, 1]}) == (5, 5)
    assert messages.reply_delay({"pm_delay": [4]}) == (4, 4)
    assert messages.reply_delay({}) == (0, 0)


def test_no_second_reply_within_20_seconds_and_it_is_not_counted() -> None:
    book = messages.ReplyBook()
    c = cfg(most=2)
    assert book.answer("Bob", c, now=1000) == "away"
    for when in (1000.5, 1005, 1019.9):
        assert book.answer("Bob", c, now=when) is None
    assert book.people["bob"]["count"] == 1
    assert book.answer("Alice", c, now=1005) == "away"           # another person has their own 20 seconds
    assert book.answer("Bob", c, now=1020) == "away"
    assert book.answer("Bob", c, now=1030) is None               # the goodbye waits its 20 seconds too
    assert book.answer("Bob", c, now=1040) == "bye"


def test_the_20_seconds_run_from_when_the_reply_went() -> None:
    book = messages.ReplyBook()
    c = cfg(delay=(10, 10))
    assert book.answer("Bob", c, now=1000, wait=10) == "away"
    assert book.answer("Bob", c, now=1025, wait=10) is None      # still waiting, or gone a moment ago
    book.sent("Bob", 1012)                                       # it went 2 seconds late (other lines first)
    assert book.answer("Bob", c, now=1031, wait=10) is None
    assert book.answer("Bob", c, now=1032, wait=10) == "away"


def test_a_line_the_player_types_before_the_reply_is_due_is_not_the_reply() -> None:
    book = messages.ReplyBook()
    c = cfg(delay=(60, 60))
    assert book.answer("Bob", c, now=1000, wait=60) == "away"
    book.sent("Bob", 1001)
    assert book.people["bob"]["waiting"] and book.people["bob"]["replied"] == 1060
    book.sent("Bob", 1060)
    assert not book.people["bob"]["waiting"]
    book.sent("Bob", 1100)                                       # and what is typed after it changes nothing
    assert book.people["bob"]["replied"] == 1060
    book.sent("Stranger never seen", 1100)
    assert list(book.people) == ["bob"]


def test_the_quiet_after_the_goodbye_runs_from_when_it_went() -> None:
    book = messages.ReplyBook()
    c = cfg(quiet=1, most=0)
    assert book.answer("Bob", c, now=1000) == "bye"
    book.sent("Bob", 1030)
    assert book.answer("Bob", c, now=1089) is None
    assert book.answer("Bob", c, now=1090) == "bye"              # a new round: the count started over


def test_a_goodbye_with_no_goodbye_line_still_starts_the_quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(messages, "goodbyes", stand_in(messages.goodbyes, lambda: []))
    book = messages.ReplyBook()
    c = cfg(quiet=1, most=1)
    assert book.answer("Bob", c, now=1000) == "away"
    assert book.answer("Bob", c, now=1030) is None
    assert book.answer("Bob", c, now=1080) is None               # quiet: 1030 + 60
    assert book.answer("Bob", c, now=1090) == "away"


def test_the_silence_that_starts_over_outlasts_the_delay_set() -> None:
    book = messages.ReplyBook()
    c = cfg(quiet=1, delay=(100, 300), most=20)
    assert book.answer("Bob", c, now=1000, wait=300) == "away"
    book.sent("Bob", 1300)
    assert book.answer("Bob", c, now=1610, wait=300) == "away"   # 310 s of silence: not longer than 320
    assert book.people["bob"]["count"] == 2
    book.sent("Bob", 1910)
    assert book.answer("Bob", c, now=2231, wait=300) == "away"   # longer: they start over
    assert book.people["bob"]["count"] == 1


def test_with_no_delay_the_silence_is_the_quiet_time_as_before() -> None:
    book = messages.ReplyBook()
    c = cfg(quiet=1, most=20)
    assert book.answer("Bob", c, now=1000) == "away"
    assert book.answer("Bob", c, now=1059) == "away" and book.people["bob"]["count"] == 2
    assert book.answer("Bob", c, now=1120) == "away" and book.people["bob"]["count"] == 1


class Bot:
    """One side of a conversation: a Messenger with its own settings, on a fake agent."""

    def __init__(self, name: str, settings: dict[str, Any], clock: Clock) -> None:
        self.name, self.settings = name, settings
        self.link = FakeLink()
        self.host = FakeHost(run=types.SimpleNamespace(), character=name)
        self.m = messages.Messenger(1, self.host, clock=clock)
        self.m.link = self.link
        self.read = 0

    def new_lines(self) -> int:
        sent = [line for line in self.link.sent if line.startswith("pm ")]
        new, self.read = len(sent) - self.read, len(sent)
        return new


def converse(monkeypatch: pytest.MonkeyPatch, first: dict[str, Any], second: dict[str, Any]) -> int:
    """Two bots answering each other for a night, after one line from the second to the first. How many lines they
    sent."""
    clock = Clock()
    a, b = Bot("Hero", first, clock), Bot("Bob", second, clock)
    monkeypatch.setattr(messages.random, "uniform", stand_in(messages.random.uniform, lambda a, b: b))
    on_the_way: list[tuple[float, Bot, Bot]] = [(clock.now, b, a)]       # (arrives, from, to)
    total = 0
    end = clock.now + 12 * 3600
    while clock.now < end:
        due = [t for t, _f, _t in on_the_way]
        due += [max(when, x.m.last_sent + messages.GAP) for x in (a, b) for _to, _n, _x, when in x.m.queued()]
        if not due:
            break
        clock.now = max(clock.now, min(due)) + 0.001
        for arrival in [x for x in on_the_way if x[0] <= clock.now]:
            on_the_way.remove(arrival)
            _when, sender, to = arrival
            monkeypatch.setattr(messages, "config", stand_in(messages.config, lambda to=to: to.settings))
            to.m.received({"id": 5, "name": sender.name, "text": "hello there"})
        for x, other in ((a, b), (b, a)):
            x.m.flush()
            for _line in range(x.new_lines()):
                total += 1
                on_the_way.append((clock.now + 0.3, x, other))
        assert total < 100, "the two bots go on answering each other"
    return total


@pytest.mark.parametrize("first, second", [
    (cfg(), cfg()),                                              # the defaults
    (cfg(quiet=1), cfg(quiet=1)),
    (cfg(quiet=1, delay=(25, 25)), cfg(quiet=1, delay=(25, 25))),
    (cfg(quiet=1, delay=(70, 70)), cfg(quiet=1, delay=(70, 70))),          # a delay longer than the quiet
    (cfg(quiet=1, delay=(100, 300)), cfg(quiet=1, delay=(100, 300))),
    (cfg(quiet=1, delay=(30, 30)), cfg(quiet=1, delay=(300, 300))),        # one far slower than the other
    (cfg(quiet=1, delay=(300, 300), most=20), cfg(quiet=5, delay=(30, 30), most=1)),
    (cfg(quiet=1, delay=(70, 70), most=20), cfg(quiet=1, delay=(70, 70), most=20)),
])
def test_two_bots_answering_each_other_come_to_an_end(
        monkeypatch: pytest.MonkeyPatch, first: dict[str, Any], second: dict[str, Any]) -> None:
    most = max(first["pm_max_replies"], second["pm_max_replies"])
    assert converse(monkeypatch, first, second) <= 2 * (most + 1) + 1


def test_three_lines_in_fifteen_seconds_get_one_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    hero = Bot("Hero", cfg(), clock)
    monkeypatch.setattr(messages, "config", stand_in(messages.config, lambda: hero.settings))
    for _n in range(3):
        hero.m.received({"id": 5, "name": "Bob", "text": "hello there"})
        hero.m.flush()                                           # gone before the next one comes
        clock.advance(7)
    assert hero.new_lines() == 1
    said = [entry[0] for entry in hero.host.logs]
    assert said.count("message from Bob: hello there") == 3      # each of theirs is still shown
