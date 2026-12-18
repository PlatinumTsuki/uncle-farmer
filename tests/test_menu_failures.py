"""A menu choice that can't be made: what the bot says, what it leaves open, and what it may retry.

The agent answers `error: <why>` for a read that failed before it touched anything (the game busy,
no world, no window) and for a failure inside the game's own Enter; only the second may have
chosen. Every way out of choose() without a choice says why and leaves no menu of ours open.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from conftest import Clock, JsonOnly, as_bot, returning
from test_dialogs import DlgBot, TimelineBot, entry, menu
from test_menu_navigation import SIG, WrapBot

from unclefarmer import paths
from unclefarmer.engine import menus
from unclefarmer.engine.botparts.base import Stopped


@pytest.fixture(autouse=True)
def dialogs_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LOGS", str(tmp_path))


BEFORE_ANY_GESTURE = [
    "error: busy: the game kept changing a dialog",
    "error: noworld: the game's connection is closed",
    "error: noworld: not logged in",
    "error: nowin: no game.Win frame",
    "error: fields moved: game.y.g",
]


class SpokenBot(WrapBot):
    def __init__(self, top: dict[str, Any], **kw: Any) -> None:
        super().__init__(top, **kw)
        self.spoken: list[str] = []

    def log(self, line: str, speak: bool = False) -> None:
        super().log(line, speak)
        if speak:
            self.spoken.append(line)


# ================================================================ errors that touched nothing
@pytest.mark.parametrize("answer", BEFORE_ANY_GESTURE)
def test_an_error_before_any_gesture_is_not_a_final_stop(monkeypatch: pytest.MonkeyPatch, answer: str) -> None:
    b = WrapBot(menu([entry("Alpha")]))
    monkeypatch.setattr(b.agent, "send", returning(answer))
    assert b.choose(r"^Alpha$") is not None          # chosen with the keys, as after a refusal
    assert b.keys == ["enter"]


@pytest.mark.parametrize("answer", ["error: java.lang.NullPointerException", "", "garbage"])
def test_an_error_that_may_have_chosen_still_stops_for_good(monkeypatch: pytest.MonkeyPatch, answer: str) -> None:
    b = WrapBot(menu([entry("Alpha")]))
    monkeypatch.setattr(b.agent, "send", returning(answer))
    with pytest.raises(Stopped) as stop:
        b.choose(r"^Alpha$")
    assert stop.value.final is True
    assert b.keys == []


class PickBot:
    """What menus.pick uses of the bot, with an agent that answers every request the same."""

    agent_version = 60

    def __init__(self, answer: str) -> None:
        self.clock = Clock()
        self.answer = answer
        self.lines: list[str] = []
        self.sent: list[str] = []
        self.a = self

    def send(self, line: str) -> str:
        self.sent.append(line)
        return self.answer

    def json(self, line: str) -> dict[str, Any]:
        return {}

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)

    def dialog(self) -> dict[str, Any]:
        return {"ok": True, "open": 0, "top": None}

    def note_dialog(self, d: dict[str, Any], why: str) -> None:
        pass

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)


@pytest.mark.parametrize("answer", BEFORE_ANY_GESTURE)
def test_a_pick_that_touched_nothing_chooses_nothing_and_goes_on_by_text(answer: str) -> None:
    b = PickBot(answer)
    assert menus.pick(as_bot(b), menus.SHARD_MARKET, item_id=20385, settle=False) is None


def test_a_pick_that_may_have_chosen_stops_for_good() -> None:
    b = PickBot("error: java.lang.IllegalStateException")
    with pytest.raises(Stopped) as stop:
        menus.pick(as_bot(b), menus.SHARD_MARKET, item_id=20385, settle=False)
    assert stop.value.final is True


# ================================================================ a menu that changed since the reading
class ReplacedBot(WrapBot):
    """The menu was replaced (new object, new signature, same entry) just after the bot first read it."""

    def __init__(self, always: bool = False) -> None:
        super().__init__({"instance": 10, **menu([entry("Alpha")])}, version=87,
                         refuse="the menu changed since it was read" if always else "")
        self.stale = dict(self.top or {})
        self.always = always
        self.shown = 0
        self.top = {"instance": 11, "sig": SIG + 1, **menu([entry("Alpha")])}

    def dialog(self) -> dict[str, Any]:
        self.reads += 1
        self.shown += 1
        if self.always:
            self.top = {"instance": 10 + self.shown, "sig": SIG + self.shown, **menu([entry("Alpha")])}
        elif self.shown == 1:
            return {"ok": True, "open": 1, "top": self.stale}
        return {"ok": True, "open": 1 if self.open else 0, "top": self.top if self.open else None}


def test_a_refusal_because_the_menu_changed_reads_it_again() -> None:
    b = ReplacedBot()
    assert b.choose(r"^Alpha$") is not None
    assert b.keys == []                                 # no walk with a reading that is out of date
    assert len(b.agent.sent) == 2 and b.agent.sent[-1] == f"choose 0 0 {SIG + 1} 11"
    assert not any("couldn't move" in line for line in b.logs)


def test_a_menu_that_keeps_changing_is_given_up_after_a_few_readings() -> None:
    b = ReplacedBot(always=True)
    assert b.choose(r"^Alpha$") is None
    assert 2 <= len(b.agent.sent) <= 4
    assert b.keys == []


# ================================================================ leaving a menu of ours open
def test_a_cursor_that_wont_move_leaves_no_menu_open() -> None:
    b = DlgBot(top=menu([entry("Alpha")], [entry("Beta")]), frozen=True)
    assert b.choose(r"^Beta$") is None
    assert b.closed == 1


class ClaimedBot(SpokenBot):
    """Its walk to the entry says it arrived, whatever the cursor shows; the agent's `input` answers
    from a list (the last one repeats)."""

    def __init__(self, top: dict[str, Any], boxes: list[bool]) -> None:
        super().__init__(top, version=40)
        self.boxes = boxes
        self.a = JsonOnly(self.input_state)

    def input_state(self, line: str) -> dict[str, Any]:
        if line != "input":
            return {}
        return {"ok": True, "open": self.boxes.pop(0) if len(self.boxes) > 1 else self.boxes[0]}

    def _move_to(self, top: dict[str, Any], r: int, c: int) -> dict[str, Any] | None:
        return top


def test_a_cursor_that_is_not_on_the_entry_at_the_end_leaves_no_menu_open() -> None:
    b = ClaimedBot(menu([entry("Alpha")], [entry("Beta")]), [False])      # said arrived; the cursor is on Alpha
    assert b.choose(r"^Beta$") is None
    assert "enter" not in b.keys
    assert b.closed == 1
    assert any("nothing chosen" in line for line in b.spoken)


def test_a_box_that_opened_over_the_menu_is_left_alone() -> None:
    top = menu([entry("Alpha")], [entry("Beta")])
    top["row"] = 1
    b = ClaimedBot(top, [False, True])        # no box when the choice began, one before Enter
    assert b.choose(r"^Beta$") is None
    assert "enter" not in b.keys and b.closed == 0
    assert any("nothing chosen" in line for line in b.spoken)


# ================================================================ saying why
def test_a_text_box_in_the_way_is_said_aloud() -> None:
    b = SpokenBot(menu([entry("Alpha")]), version=40)
    b.a = JsonOnly(lambda line: {"ok": True, "open": True})
    assert b.choose(r"^Alpha$") is None
    assert b.keys == [] and b.closed == 0
    assert any("text box" in line for line in b.spoken)


def test_no_menu_open_is_logged() -> None:
    b = SpokenBot(menu([entry("Alpha")]), version=40)
    b.open = False
    assert b.choose(r"^Alpha$") is None
    assert any("no menu is open" in line for line in b.logs)


class SpokenTimelineBot(TimelineBot):
    def __init__(self, top: dict[str, Any], timeline: list[tuple[float, dict[str, Any]]]) -> None:
        super().__init__(top, timeline)
        self.spoken: list[str] = []

    def log(self, line: str, speak: bool = False) -> None:
        if speak:
            self.spoken.append(line)


def test_a_menu_replaced_while_waiting_for_its_entry_is_said() -> None:
    loading: dict[str, Any] = {"ok": True, "open": 1, "top": {"instance": 1, **menu([entry("Loading")])}}
    replaced: dict[str, Any] = {"ok": True, "open": 1, "top": {"instance": 2, **menu([entry("Alpha")])}}
    b = SpokenTimelineBot(loading["top"], [(0.0, loading), (0.3, replaced)])
    b.chosen_at = b.test_clock.now
    spoken = b.spoken
    assert b.choose(r"^Alpha$", keys=True) is None          # a different menu now: not this caller's choice
    assert b.keys == [] and b.closed == 0
    assert any("changed" in line for line in spoken)


def test_an_empty_menu_replaced_by_the_real_one_is_followed() -> None:
    empty: dict[str, Any] = {"ok": True, "open": 1, "top": {"instance": 1, **menu([])}}
    ready: dict[str, Any] = {"ok": True, "open": 1, "top": {"instance": 2, **menu([entry("Alpha")])}}
    b = TimelineBot(ready["top"], [(0.0, empty), (0.489, ready)])
    b.chosen_at = b.test_clock.now
    assert b.choose(r"^Alpha$", keys=True) is not None
    assert b.keys == ["enter"] and b.closed == 0


class OtherStepBot(ReplacedBot):
    """The reading was of one step of an NPC's talk; by the time of the choice another has replaced it."""

    def __init__(self, service: int) -> None:
        super().__init__()
        self.stale = {**self.stale, "kind": 1, "npc": 7, "service": 2}
        self.top = {**self.top, "kind": 1, "npc": 7, "service": service}


def test_a_menu_of_another_step_is_not_chosen_in() -> None:
    b = OtherStepBot(service=3)
    assert b.choose(r"^Alpha$") is None              # the same words in the next step are not this caller's choice
    assert len(b.agent.sent) == 1 and b.keys == []
    assert b.closed == 0


def test_a_menu_of_the_same_step_is_read_again() -> None:
    b = OtherStepBot(service=2)
    assert b.choose(r"^Alpha$") is not None
    assert len(b.agent.sent) == 2 and b.keys == []
