# pyright: reportPrivateUsage=false
"""The messenger's queue of answers is filled by other threads (a run's `tell`, a chore) while its own
thread reads it: neither a read nor a send may break the other."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import pytest
from conftest import stand_in

from test_messages_extra import make
from unclefarmer.clock import CLOCK


class Probe(float):
    """A time that, the first time it is compared, makes another thread send a line - as a run's
    thread can at any moment - and gives it a moment to finish."""

    other: Callable[[], None]
    done: bool
    thread: threading.Thread | None

    def __new__(cls, value: float, other: Callable[[], None]) -> Probe:
        self = super().__new__(cls, value)
        self.other = other
        self.done = False
        self.thread = None
        return self

    def poke(self) -> None:
        if not self.done:
            self.done = True
            self.thread = threading.Thread(target=self.other)
            self.thread.start()
            self.thread.join(0.3)          # blocked meanwhile, if the queue is guarded

    def finish(self) -> None:
        assert self.thread is not None
        self.thread.join(5)

    def __le__(self, o: Any) -> bool:
        self.poke()
        return float.__le__(self, o)

    def __ge__(self, o: Any) -> bool:
        self.poke()
        return float.__ge__(self, o)

    def __lt__(self, o: Any) -> bool:
        self.poke()
        return float.__lt__(self, o)

    def __gt__(self, o: Any) -> bool:
        self.poke()
        return float.__gt__(self, o)


@pytest.fixture(autouse=True)
def _now(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(CLOCK, "time", stand_in(CLOCK.time, lambda: 100.0))


def test_a_line_sent_by_another_thread_while_flush_reads_the_queue() -> None:
    m = make()
    probe = Probe(500.0, lambda: m.send(2, "Cy", "new", 500.0))                               # not due yet
    m.outbox.append((1, "Ann", "a", probe))
    m.outbox.append((1, "Bob", "b", 0.0))
    m.flush()                                       # used to raise: deque mutated during iteration
    probe.finish()
    assert m.fake.sent == ["pm 1 b"]
    assert sorted(item[2] for item in m.outbox) == ["a", "new"]


def test_a_first_in_line_sent_meanwhile_is_not_taken_for_the_one_sent() -> None:
    m = make()
    probe = Probe(0.0, lambda: m.send(2, "Cy", "answer", 0.0, first=True))
    m.outbox.append((1, "Ann", "a", probe))
    m.flush()
    probe.finish()
    assert m.fake.sent == ["pm 1 a"]
    assert [item[2] for item in m.outbox] == ["answer"]         # the new answer is still queued, once


def test_a_line_sent_by_another_thread_while_wait_for_reads_the_queue() -> None:
    m = make()
    probe = Probe(0.0, lambda: m.send(2, "Cy", "new", 500.0))
    m.outbox.append((1, "Ann", "a", probe))
    m.outbox.append((1, "Bob", "b", 500.0))
    assert m.wait_for() == 0.0                      # used to raise: deque mutated during iteration
    probe.finish()
    assert len(m.outbox) == 3


def test_help_keeps_its_hint_right_after_its_list_while_another_thread_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    m = make()
    real = m.send
    started: list[threading.Thread] = []

    def send(to: int, name: str, text: str, when: float = 0.0, first: bool = False) -> None:
        real(to, name, text, when, first)
        if not started:                             # another thread answers as soon as the list is queued
            thread = threading.Thread(target=lambda: real(2, "Cy", "other", 0.0, True))
            started.append(thread)
            thread.start()
            thread.join(0.3)                        # blocked meanwhile, if the two steps are one

    monkeypatch.setattr(m, "send", send)
    m.cmd_help(1, "Ann", "")
    started[0].join(5)
    texts = [item[2] for item in m.outbox]
    assert len(texts) == 3 and "other" in texts
    at = next(k for k, text in enumerate(texts) if text.startswith("Commands"))
    hint_at = next(k for k, text in enumerate(texts) if text.startswith("Send help"))
    assert hint_at == at + 1                            # the hint follows its list


def test_help_puts_its_hint_second() -> None:
    m = make()
    m.cmd_help(1, "Ann", "")
    assert len(m.outbox) == 2 and "Commands" in m.outbox[0][2] and "Send help" in m.outbox[1][2]
