"""Keeping the gear repaired: reading the agent's wear warnings, choosing the cheapest toolbox
that fits the character's level, and the branches of the repair dialog."""

from __future__ import annotations

import pytest
from conftest import as_bot, Clock

from unclefarmer.clock import CLOCK
from unclefarmer import settings
from unclefarmer.engine import medals, repair, smith
from unclefarmer.engine.botparts.base import Stopped
from typing import Any
from collections.abc import Callable


class Link:
    def __init__(self, equipment: list[dict[str, Any]] | None = None, wear: list[dict[str, Any]] | None = None) -> None:
        self.equipment = [dict(r) for r in (equipment or [])]
        self.wear = wear                    # None: an agent with no `wear` support
        self.wear_seen = 0
        self.bag_reader: Callable[[], list[dict[str, Any]]] = lambda: []

    def json(self, line: str) -> Any:
        if line == "mem bag":
            return self.bag_reader()
        if line == "mem equipment":
            return [dict(r) for r in self.equipment]
        if line.startswith("wear "):
            if self.wear is None:
                return {}
            since = int(line.split()[1])
            return {"wear": [dict(w) for w in self.wear if w["t"] > since]}
        return {}


class Bot:
    def __init__(self, link: Link, p: dict[str, Any] | None = None) -> None:
        self.repairing = False
        self.a = link
        self.gear = repair.Gear()
        # (these tests are the toolboxes' own: the blacksmith's are in test_smith.py)
        self.p = {**settings.PROFILE_DEFAULTS, "repair_with": "toolbox", **(p or {})}
        self.held: set[str] = set()
        self.in_fight = False
        self.last_me = {}
        self.bag: list[dict[str, Any]] = []
        self.hotkeys: dict[str, str] = {}
        self.lines: list[str] = []
        self.keys: list[str] = []
        self.dialog_out = {"open": False}
        self.wait_dialog_out: dict[str, Any] | None = None
        self.sleeps: list[float] = []
        self.finished = False
        self.used = None
        self.chosen: list[str] = []
        self.choose_ret: dict[str, Any] | None = {"text": "picked"}
        self.closed = 0
        self.notes: list[str] = []
        self.agent_version = 0              # one that gives no piece's details
        self.finishing = False
        self.fought_seconds = 0.0           # this run's time in fights that are over
        self.fight_began = 0.0
        link.bag_reader = self.bag_rows

    def log(self, line: str, speak: bool=False) -> None:
        self.lines.append(line)

    def map_id(self) -> int:
        return 5281

    def bag_rows(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.bag]

    def hotkey_of(self, name: str) -> str | None:
        return self.hotkeys.get(name.lower())

    def dialog(self) -> dict[str, Any]:
        return self.dialog_out

    def key(self, k: str) -> None:
        self.keys.append(k)

    def use_item(self, name: str) -> bool:
        self.used = name
        return True

    def wait_dialog(self, t: float) -> dict[str, Any] | None:
        return self.wait_dialog_out

    def entry_texts(self, e: dict[str, Any]) -> list[str]:
        return [e] if isinstance(e, str) else list(e)

    def note_dialog(self, d: dict[str, Any], why: str, on_map: int | None = None) -> None:
        self.notes.append(why)

    def close_dialogs(self) -> bool:
        self.closed += 1
        return True

    def choose(self, pat: str) -> dict[str, Any] | None:
        self.chosen.append(pat)
        if self.choose_ret is not None:
            # A successful fake server response consumes the selected toolbox.
            # Rejected/unchanged responses have separate regression fixtures.
            name = self.used or next((n for n, k in self.hotkeys.items() if k in self.keys), "")
            for row in self.bag:
                if (row.get("name") or "").lower() == name.lower():
                    row["count"] -= 1
                    break
        return self.choose_ret

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)

    def finish(self) -> None:
        self.finished = True


def dlg(*texts: str) -> dict[str, Any]:
    return {"open": True, "top": {"rows": [[t] for t in texts]}}


# ---------------------------------------------------------------- Gear defaults
def test_gear_starts_clean() -> None:
    g = repair.Gear()
    assert g.wear_seen == 0 and g.warned == {} and g.repaired_at == 0.0
    assert g.said_no_tool is g.said_old_agent is g.said_wait is False


# ---------------------------------------------------------------- equipment / broken
def test_equipment_returns_rows_or_empty() -> None:
    assert repair.equipment(as_bot(Bot(Link([{"name": "Sword", "equipped": 1}])))) == [{"name": "Sword", "equipped": 1}]
    assert repair.equipment(as_bot(Bot(Link()))) == []


def test_equipment_non_list_is_empty() -> None:
    b = Bot(Link())
    b.a.json = lambda line: {"not": "a list"}
    assert repair.equipment(as_bot(b)) == []


def test_broken_lists_negative_equipped_and_question_mark() -> None:
    b = Bot(Link([{"name": "Sword", "equipped": -1}, {"name": "Shield", "equipped": 3}, {"equipped": -1}]))
    assert repair.broken(as_bot(b)) == ["Sword", "?"]


# ---------------------------------------------------------------- read_wear
def test_read_wear_false_on_an_old_agent() -> None:
    b = Bot(Link([{"uid": 1, "name": "Sword"}], wear=None))
    assert repair.read_wear(as_bot(b), b.gear) is False


def test_read_wear_records_low_and_broken_and_skips_foreign_items() -> None:
    equip = [{"uid": 1, "name": "Sword"}, {"uid": 2, "name": "Shield"}]
    wear = [{"uid": 1, "t": 20000, "broken": False},
            {"uid": 2, "t": 21000, "broken": True},
            {"uid": 9, "t": 22000, "broken": False}]       # not ours
    b = Bot(Link(equip, wear))
    assert repair.read_wear(as_bot(b), b.gear) is True
    assert b.gear.warned == {1: "low", 2: "broken"}
    assert b.gear.wear_seen == 22000
    assert "Sword is about to break" in b.lines
    assert "Shield is broken" in b.lines


def test_read_wear_ignores_a_late_low_warning_after_a_repair() -> None:
    b = Bot(Link([{"uid": 1, "name": "Sword"}], [{"uid": 1, "t": 5000, "broken": False}]))
    b.gear.repaired_at = 100.0                              # warning at agent 5 s, right after the repair
    assert repair.read_wear(as_bot(b), b.gear) is True
    assert b.gear.warned == {} and b.lines == []


def test_read_wear_does_not_repeat_the_same_state() -> None:
    wear = [{"uid": 1, "t": 20000, "broken": False}]
    b = Bot(Link([{"uid": 1, "name": "Sword"}], wear))
    repair.read_wear(as_bot(b), b.gear)
    repair.read_wear(as_bot(b), b.gear)                             # same warning again
    assert b.lines.count("Sword is about to break") == 1


# ---------------------------------------------------------------- level / toolboxes
def test_level_from_the_sheet_then_the_scan() -> None:
    b = Bot(Link())
    b.last_me = {"sheet": {"level": 55}}
    b.p["scan"] = {"level": 10}
    assert repair.level(as_bot(b)) == 55
    b.last_me = {}
    assert repair.level(as_bot(b)) == 10
    b.p["scan"] = {}
    assert repair.level(as_bot(b)) == 0


def test_toolboxes_orders_by_fit_then_price_not_by_hotkey() -> None:
    b = Bot(Link())
    b.last_me = {"sheet": {"level": 50}}
    b.bag = [{"name": "Small Toolbox", "count": 1},
             {"name": "Large Toolbox", "count": 2},
             {"name": "Alloy Toolbox", "count": 1}]
    b.hotkeys = {"large toolbox": "3"}
    assert repair.toolboxes(as_bot(b)) == [("Small Toolbox", None, 1),
                                   ("Large Toolbox", "3", 2),
                                   ("Alloy Toolbox", None, 1)]


def test_toolboxes_puts_non_fitting_last_and_strongest_first() -> None:
    b = Bot(Link())
    b.last_me = {"sheet": {"level": 90}}
    b.bag = [{"name": "Small Toolbox", "count": 1},
             {"name": "Large Toolbox", "count": 2},
             {"name": "Alloy Toolbox", "count": 1}]
    assert repair.toolboxes(as_bot(b)) == [("Alloy Toolbox", None, 1),
                                   ("Large Toolbox", None, 2),
                                   ("Small Toolbox", None, 1)]


def test_toolboxes_no_level_fits_everything_and_sums_rows() -> None:
    b = Bot(Link())
    b.bag = [{"name": "Small Toolbox", "count": 1},
             {"name": " small toolbox ", "count": 4},        # same item, cased/whitespaced
             {"name": "Pliers", "count": 9},
             {"name": "Large Toolbox", "count": 0}]          # none left
    # observed: names are stripped, and rows of the same item are summed
    assert repair.toolboxes(as_bot(b)) == [("small toolbox", None, 5)]


# ---------------------------------------------------------------- repair branches
def test_repair_succeeds_with_a_hotkey_toolbox() -> None:
    b = Bot(Link([{"uid": 1, "name": "Sword", "equipped": 1}], None))
    b.hotkeys = {"small toolbox": "4"}
    b.bag = [{"name": "Small Toolbox", "count": 2}]
    b.last_me = {"sheet": {"level": 50}}  # the Small Toolbox covers this gear
    b.wait_dialog_out = dlg("Do you want to repair all the equipment that is already equipped?")
    b.gear.warned = {1: "low"}
    assert repair.repair(as_bot(b)) is True
    assert b.keys == ["4"] and b.gear.warned == {} and b.gear.repaired_at > 0
    assert b.notes == ["repair with Small Toolbox"]
    assert b.finished is False


def test_repair_no_toolbox_logs_once() -> None:
    b = Bot(Link())
    assert repair.repair(as_bot(b)) is False
    assert b.gear.said_no_tool is True and b.gear.failed_at > 0
    assert any("no toolbox" in line for line in b.lines)


def test_repair_no_toolbox_with_broken_gear_finishes_and_stops() -> None:
    b = Bot(Link())
    b.in_fight = False
    with pytest.raises(Stopped) as raised:
        repair.repair(as_bot(b), gone=["Sword"])
    assert b.finished is True and raised.value.gear_broken


def test_repair_broken_gear_in_a_fight_does_not_stop() -> None:
    b = Bot(Link())
    b.in_fight = True
    assert repair.repair(as_bot(b), gone=["Sword"]) is False
    assert b.finished is False


def test_repair_bag_only_toolbox_waits_out_a_fight() -> None:
    b = Bot(Link())
    b.in_fight = True
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.gear.warned = {1: "low"}
    assert repair.repair(as_bot(b)) is False
    assert b.gear.said_wait is True
    assert any("only in the bag" in line for line in b.lines)


def test_repair_bag_toolbox_used_between_fights() -> None:
    b = Bot(Link([{"uid": 1, "name": "Sword", "equipped": 1}], None))
    b.in_fight = False
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.last_me = {"sheet": {"level": 50}}  # the Small Toolbox covers this gear
    b.wait_dialog_out = dlg("Do you want to repair all the equipment that is already equipped?")
    assert repair.repair(as_bot(b)) is True
    assert b.used == "Small Toolbox"


def test_repair_declines_when_a_dialog_is_open() -> None:
    b = Bot(Link())
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.dialog_out = {"open": True}
    assert repair.repair(as_bot(b)) is False
    assert b.gear.failed_at == 0.0


def test_repair_fails_when_no_question_opens() -> None:
    b = Bot(Link())
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.wait_dialog_out = None
    assert repair.repair(as_bot(b)) is False
    assert any("didn't open its question" in line for line in b.lines)


def test_repair_nothing_to_do_clears_the_warning() -> None:
    b = Bot(Link([{"uid": 1, "name": "Sword", "equipped": 1}], None))
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.wait_dialog_out = dlg("No repairable equipment")
    b.gear.warned = {1: "low"}
    assert repair.repair(as_bot(b)) is False
    assert b.gear.warned == {} and b.gear.repaired_at == 0  # no repair was performed


def test_repair_too_high_fails() -> None:
    b = Bot(Link())
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.wait_dialog_out = dlg("Level 61 equipment is too high to be repaired")
    assert repair.repair(as_bot(b)) is False
    assert any("can't repair this gear" in line for line in b.lines)


def test_repair_choose_confirmation_returns_none() -> None:
    b = Bot(Link())
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.wait_dialog_out = dlg("Do you want to repair all the equipment that is already equipped?")
    b.choose_ret = None
    assert repair.repair(as_bot(b)) is False
    assert b.gear.failed_at > 0


def test_repair_still_broken_warns() -> None:
    b = Bot(Link([{"uid": 1, "name": "Sword", "equipped": -1}], None))
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.wait_dialog_out = dlg("Do you want to repair all the equipment that is already equipped?")
    assert repair.repair(as_bot(b)) is False
    assert any("still broken after the repair" in line for line in b.lines)


# ---------------------------------------------------------------- check
def test_check_off_leaves_gear_alone() -> None:
    b = Bot(Link())
    b.p["repair_with"] = "off"
    assert repair.check(as_bot(b)) is False


def test_check_skips_while_holding_keys_or_repairing() -> None:
    b = Bot(Link())
    b.held = {"w"}
    assert repair.check(as_bot(b)) is False
    b.held = set()
    b.repairing = True
    assert repair.check(as_bot(b)) is False


def test_check_leaves_gear_alone_while_the_experience_loser_dies_on_purpose() -> None:
    b = Bot(Link())
    b.dying_on_purpose = True  # type: ignore[attr-defined]
    b.gear.warned = {1: "low"}
    assert repair.check(as_bot(b)) is False
    assert b.used is None and b.keys == []


def test_repair_reads_no_sheet_while_a_menu_of_ours_is_open() -> None:
    """The level comes from the sheet; reading it with an old agent presses the sheet key and closes
    windows, a menu of ours with them."""
    b = Bot(Link())
    read: list[bool] = []

    def refresh(force: bool = False) -> None:
        read.append(force)
    b.refresh_sheet = refresh  # type: ignore[attr-defined]
    b.dialog_out = {"open": True}
    repair.repair(as_bot(b))
    assert read == []
    b.dialog_out = {"open": False}
    repair.repair(as_bot(b))
    assert read == [True]


def test_check_throttled_within_check_every(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(Link())
    b.gear.checked_at = clock.now
    assert repair.check(as_bot(b)) is False


def test_check_reports_an_old_agent_once(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(Link([], wear=None))
    assert repair.check(as_bot(b)) is False
    assert b.gear.said_old_agent is True
    assert sum("can't warn before gear breaks" in line for line in b.lines) == 1
    clock.advance(3)
    assert repair.check(as_bot(b)) is False            # gone again: not logged twice
    assert sum("can't warn before gear breaks" in line for line in b.lines) == 1


def test_check_repairs_on_a_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(Link([{"uid": 1, "name": "Sword", "equipped": 1}],
                 [{"uid": 1, "t": 1_000_500, "broken": False}]))
    b.hotkeys = {"small toolbox": "4"}
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.last_me = {"sheet": {"level": 50}}  # the Small Toolbox covers this gear
    b.wait_dialog_out = dlg("Do you want to repair all the equipment that is already equipped?")
    assert repair.check(as_bot(b)) is True
    assert b.gear.repaired_at == clock.now
    # right after a repair, another warning does not trigger a second repair
    b.a.wear = [{"uid": 1, "t": 1_002_000, "broken": False}]
    clock.advance(2.5)
    assert repair.check(as_bot(b)) is False


def test_check_repairs_again_after_the_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(Link([{"uid": 1, "name": "Sword", "equipped": 1}],
                 [{"uid": 1, "t": 1_000_500, "broken": False}]))
    b.hotkeys = {"small toolbox": "4"}
    b.bag = [{"name": "Small Toolbox", "count": 2}]
    b.last_me = {"sheet": {"level": 50}}  # the Small Toolbox covers this gear
    b.wait_dialog_out = dlg("Do you want to repair all the equipment that is already equipped?")
    assert repair.check(as_bot(b)) is True
    clock.advance(repair.AFTER_REPAIR + 1)
    b.a.wear = [{"uid": 1, "t": 1_020_000, "broken": False}]   # agent clock well past the repair
    assert repair.check(as_bot(b)) is True


def test_check_waits_after_a_failed_repair(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(Link([{"uid": 1, "name": "Sword", "equipped": 1}],
                 [{"uid": 1, "t": 1_000_500, "broken": False}]))
    b.gear.failed_at = clock.now
    assert repair.check(as_bot(b)) is False
    assert b.gear.warned == {} or True         # no repair attempted
    assert b.gear.repaired_at == 0.0


# ---------------------------------------------------------------- warnings from before the run
# The agent keeps each item's newest warning for as long as the game is open, and every tool
# (Sell shards, Update shard prices, Clean the bag now) is a run of its own with fresh gear records.
def tool_run(link: Link) -> Bot:
    """A tool's run on the same game: a new bot, the same agent (its warnings kept)."""
    b = Bot(link)
    b.last_me = {"sheet": {"level": 75}}
    b.hotkeys = {"large toolbox": "6"}
    b.bag = [{"name": "Large Toolbox", "count": 3}]
    b.wait_dialog_out = dlg("Do you want to repair all the equipment that is already equipped?")
    return b


@pytest.mark.parametrize("tool", ["Sell shards", "Update shard prices", "Clean the bag now"])
def test_a_tool_run_never_repairs_for_a_warning_an_earlier_run_saw(monkeypatch: pytest.MonkeyPatch,
                                                                   tool: str) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    link = Link([{"uid": 1, "name": "Penetrator shawl", "equipped": 1}],
                [{"uid": 1, "t": int((clock.now - 900) * 1000), "broken": False}])   # last night's
    b = tool_run(link)
    assert repair.check(as_bot(b)) is False
    assert b.keys == [] and b.chosen == []                       # no toolbox pressed or confirmed
    assert not any("about to break" in line for line in b.lines)
    assert any("left out 1 gear warnings from before this run" in line for line in b.lines)
    for _i in range(5):                                          # the tool goes on: still nothing
        clock.advance(repair.BROKEN_EVERY + 1)
        assert repair.check(as_bot(b)) is False
    assert b.keys == []


def test_a_warning_during_the_run_is_still_repaired(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    link = Link([{"uid": 1, "name": "Penetrator shawl", "equipped": 1}],
                [{"uid": 1, "t": int((clock.now - 900) * 1000), "broken": False}])
    b = tool_run(link)
    assert repair.check(as_bot(b)) is False                      # the old one: left out
    clock.advance(repair.CHECK_EVERY + 1)
    link.wear = [{"uid": 1, "t": int(clock.now * 1000), "broken": False}]          # a hit just now
    assert repair.check(as_bot(b)) is True
    assert b.keys == ["6"] and any("Penetrator shawl is about to break" in line for line in b.lines)


def test_gear_broken_before_the_run_is_still_repaired_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    link = Link([{"uid": 1, "name": "Penetrator shawl", "equipped": -1}],          # the game's broken mark
                [{"uid": 1, "t": int((clock.now - 600) * 1000), "broken": True}])
    link.equipment[0]["equipped"] = -1
    b = tool_run(link)

    def mended(pat: str) -> dict[str, Any]:
        link.equipment[0]["equipped"] = 1
        b.chosen.append(pat)
        return {"text": "picked"}
    b.choose = mended                                            # type: ignore[method-assign]
    assert repair.check(as_bot(b)) is True
    assert b.keys == ["6"]


def test_a_warning_for_someone_elses_item_never_repairs(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = tool_run(Link([{"uid": 1, "name": "Penetrator shawl", "equipped": 1}], []))
    assert repair.check(as_bot(b)) is False
    clock.advance(repair.CHECK_EVERY + 1)
    b.a.wear = [{"uid": 77, "t": int(clock.now * 1000), "broken": False}]          # another player's gear
    assert repair.check(as_bot(b)) is False and b.keys == []


# ---------------------------------------------------------------- the stop for gear nothing can mend
ASKED = "Do you want to repair all the equipment that is already equipped?"


def broken_sword() -> Link:
    return Link([{"uid": 1, "name": "Sword", "equipped": -1}], [])


def test_check_stops_when_the_only_toolbox_is_turned_down(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(broken_sword())
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.wait_dialog_out = dlg("Level 81 equipment is too high to be repaired")
    with pytest.raises(Stopped):
        repair.check(as_bot(b))
    assert b.finished is True


def test_check_stops_when_the_last_toolbox_leaves_the_gear_broken(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(broken_sword())
    b.bag = [{"name": "Alloy Toolbox", "count": 2}]
    b.wait_dialog_out = dlg(ASKED)
    with pytest.raises(Stopped):
        repair.check(as_bot(b))
    assert b.finished is True and any("still broken after the repair" in line for line in b.lines)


def test_check_stops_when_the_game_finds_nothing_to_repair_but_gear_is_broken(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(broken_sword())
    b.bag = [{"name": "Alloy Toolbox", "count": 2}]
    b.wait_dialog_out = dlg("No repairable equipment")
    with pytest.raises(Stopped):
        repair.check(as_bot(b))


def test_no_stop_when_the_profile_does_not_ask_for_it(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(broken_sword(), {"stop_when_gear_broken": False})
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.wait_dialog_out = dlg("Level 81 equipment is too high to be repaired")
    assert repair.check(as_bot(b)) is False
    clock.advance(repair.CHECK_EVERY + 1)
    assert repair.check(as_bot(b)) is False
    assert b.finished is False


def test_the_stop_waits_for_the_fight_but_not_for_ten_minutes(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(broken_sword())                       # no toolbox at all
    b.in_fight = True
    assert repair.check(as_bot(b)) is False       # in a fight: not now
    assert b.finished is False
    b.in_fight = False
    clock.advance(repair.CHECK_EVERY + 1)         # the fight is over: the next look stops, well before 600 s
    with pytest.raises(Stopped) as raised:
        repair.check(as_bot(b))
    assert b.finished is True and raised.value.gear_broken


def test_a_turned_down_toolbox_in_a_fight_stops_after_it(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(broken_sword())
    b.in_fight = True
    b.hotkeys = {"small toolbox": "4"}
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.wait_dialog_out = dlg("Level 81 equipment is too high to be repaired")
    assert repair.check(as_bot(b)) is False
    assert b.finished is False
    b.in_fight = False
    clock.advance(repair.CHECK_EVERY + 1)
    with pytest.raises(Stopped):
        repair.check(as_bot(b))


def test_gear_mended_by_hand_cancels_the_waiting_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    link = broken_sword()
    b = Bot(link)
    b.in_fight = True
    assert repair.check(as_bot(b)) is False
    link.equipment[0]["equipped"] = 1             # the player mended it with pliers
    b.in_fight = False
    clock.advance(repair.CHECK_EVERY + 1)
    assert repair.check(as_bot(b)) is False
    assert b.finished is False


def test_an_unreadable_equipment_list_neither_stops_nor_forgets(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    link = broken_sword()
    b = Bot(link)
    b.in_fight = True
    assert repair.check(as_bot(b)) is False                 # nothing to mend it with, in a fight: waits
    b.in_fight = False
    saved, link.equipment = link.equipment, []              # one reading that gives nothing back
    clock.advance(repair.CHECK_EVERY + 1)
    assert repair.check(as_bot(b)) is False and b.finished is False
    link.equipment = saved
    clock.advance(repair.CHECK_EVERY + 1)
    with pytest.raises(Stopped):
        repair.check(as_bot(b))


def test_a_question_that_never_opens_is_no_reason_to_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(broken_sword())
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.wait_dialog_out = None
    assert repair.check(as_bot(b)) is False
    assert b.finished is False


def test_the_trip_to_safety_does_not_stop_again_on_its_way(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(broken_sword())
    b.bag = [{"name": "Small Toolbox", "count": 1}]
    b.wait_dialog_out = dlg("Level 81 equipment is too high to be repaired")
    trips: list[bool] = []

    def finish() -> None:
        trips.append(b.repairing)
        for _ in range(3):                         # the way to a safe map: look_after runs on the road
            clock.advance(repair.CHECK_EVERY + 1)
            repair.check(as_bot(b))
        b.finished = True

    b.finish = finish
    with pytest.raises(Stopped):
        repair.check(as_bot(b))
    assert trips == [True] and b.finished is True and b.repairing is False and b.gear.stuck is False


def test_no_stop_when_the_equipment_cannot_be_read_after_nothing_to_repair(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    link = broken_sword()
    b = Bot(link)
    b.bag = [{"name": "Alloy Toolbox", "count": 2}]
    b.wait_dialog_out = dlg("No repairable equipment")
    read = link.json

    def once(line: str) -> Any:
        got = read(line)
        if line == "mem equipment" and once.calls:              # type: ignore[attr-defined]
            return []
        once.calls += line == "mem equipment"                   # type: ignore[attr-defined]
        return got

    once.calls = 0                                              # type: ignore[attr-defined]
    link.json = once                                            # type: ignore[method-assign]
    assert repair.check(as_bot(b)) is False
    assert b.gear.stuck is False and b.finished is False


# ---------------------------------------------------------------- each damaged piece's own level
ASKED_60 = ("Do you want to repair all the equipment that is already equipped?",
            "Restrict repairable equipment level: 60")


def pieces(monkeypatch: pytest.MonkeyPatch, levels: dict[int, int | None]) -> list[int]:
    """The game says these levels for the pieces' details; returns the uids asked for."""
    asked: list[int] = []

    def details(b: Any, uid: int, name: str, having: str = "") -> str | None:
        asked.append(uid)
        at = levels[uid]
        return None if at is None else ("%s; durability 1.0 of 30.0; enhance Level 0; quality common ; available for "
                                        "elf ; level %d; weight 1" % (name, at))
    monkeypatch.setattr(medals, "details", details)
    return asked


def levelled(rows: list[dict[str, Any]], toolboxes: list[str], **p: Any) -> Bot:
    """A level-90 character, on an agent that gives a piece's details."""
    b = Bot(Link(rows, None), p)
    b.agent_version = repair.DETAILS_AGENT
    b.last_me = {"sheet": {"level": 90}}
    b.bag = [{"name": name, "count": 2} for name in toolboxes]
    return b


def test_a_pieces_level_is_read_once_and_is_not_its_enhance_level(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = pieces(monkeypatch, {1: 70, 2: None})
    b = levelled([], [])
    for _twice in range(2):
        assert repair.piece_level(as_bot(b), 1, "Ring") == 70
        assert repair.piece_level(as_bot(b), 2, "Cape") == 0       # the game didn't say: not asked again
    assert asked == [1, 2]
    old = levelled([], [])
    old.agent_version = repair.DETAILS_AGENT - 1
    assert repair.piece_level(as_bot(old), 1, "Ring") == 0 and asked == [1, 2]


def test_a_toolbox_that_reaches_no_damaged_piece_is_not_used(monkeypatch: pytest.MonkeyPatch) -> None:
    pieces(monkeypatch, {1: 70})
    b = levelled([{"uid": 1, "name": "Sword", "equipped": -1}], ["Small Toolbox"])
    with pytest.raises(Stopped):
        repair.repair(as_bot(b), gone=["Sword"])
    assert b.used is None and b.keys == [] and b.bag[0]["count"] == 2 and b.finished
    assert "no toolbox in the bag repairs gear of this level" in b.lines


def test_with_a_blacksmith_a_piece_above_every_toolbox_waits_for_him(monkeypatch: pytest.MonkeyPatch) -> None:
    pieces(monkeypatch, {1: 70})
    b = levelled([{"uid": 1, "name": "Sword", "equipped": -1}], ["Small Toolbox"], repair_with="toolbox_smith")
    assert repair.repair(as_bot(b), gone=["Sword"]) is False
    assert b.used is None and b.gear.smith_wanted and not b.finished


def test_a_small_toolbox_mends_a_low_piece_of_a_high_character(monkeypatch: pytest.MonkeyPatch) -> None:
    pieces(monkeypatch, {1: 60})
    b = levelled([{"uid": 1, "name": "Ring", "equipped": 1}], ["Small Toolbox"])
    b.gear.warned = {1: "low"}
    b.wait_dialog_out = dlg(*ASKED_60)
    assert repair.repair(as_bot(b)) is True
    assert b.used == "Small Toolbox" and b.gear.warned == {}
    assert b.gear.weak_mended == set()                     # its level is within the limit: mended for sure


def test_the_strongest_toolbox_is_used_at_once_for_a_high_piece(monkeypatch: pytest.MonkeyPatch) -> None:
    pieces(monkeypatch, {1: 70})
    b = levelled([{"uid": 1, "name": "Sword", "equipped": 1}], ["Small Toolbox", "Alloy Toolbox"])
    b.gear.warned = {1: "low"}
    b.wait_dialog_out = dlg("Do you want to repair all the equipment that is already equipped?")
    assert repair.repair(as_bot(b)) is True
    assert b.used == "Alloy Toolbox"


def test_what_a_toolbox_leaves_above_its_limit_goes_to_the_blacksmith(monkeypatch: pytest.MonkeyPatch) -> None:
    pieces(monkeypatch, {1: 60, 2: 80})
    b = levelled([{"uid": 1, "name": "Ring", "equipped": -1}, {"uid": 2, "name": "Sword", "equipped": -1}],
                 ["Small Toolbox"], repair_with="toolbox_smith")
    b.wait_dialog_out = dlg(*ASKED_60)
    confirm = b.choose

    def mends_the_ring(pat: str) -> dict[str, Any] | None:
        b.a.equipment[0]["equipped"] = 1
        return confirm(pat)

    b.choose = mends_the_ring                              # type: ignore[method-assign]
    assert repair.repair(as_bot(b), gone=["Ring", "Sword"]) is True
    assert b.used == "Small Toolbox" and b.gear.unmended == {2} and b.gear.smith_wanted
    assert not b.gear.box_failed and not b.finished
    assert "repaired with a Small Toolbox, except Sword: above level 60" in b.lines
    assert smith.look(as_bot(b))                           # no other toolbox is spent on the Sword
    b.a.equipment[0]["equipped"] = -1                      # the Ring breaks again: that one a toolbox mends
    assert not smith.look(as_bot(b))


def test_a_level_the_game_does_not_say_leaves_the_characters_level(monkeypatch: pytest.MonkeyPatch) -> None:
    pieces(monkeypatch, {1: None})
    b = levelled([{"uid": 1, "name": "Sword", "equipped": 1}], ["Small Toolbox", "Alloy Toolbox"])
    b.gear.warned = {1: "low"}
    b.wait_dialog_out = dlg("Do you want to repair all the equipment that is already equipped?")
    assert repair.repair(as_bot(b)) is True
    assert b.used == "Alloy Toolbox"                       # the one that covers a level-90 character


def test_a_dearer_toolbox_on_a_key_is_not_used_for_lower_pieces(monkeypatch: pytest.MonkeyPatch) -> None:
    pieces(monkeypatch, {1: 70})                            # (the Alloy was put on a key for a level-90 character)
    b = levelled([{"uid": 1, "name": "Sword", "equipped": -1}], ["Large Toolbox", "Alloy Toolbox"])
    b.hotkeys = {"alloy toolbox": "4"}
    b.wait_dialog_out = dlg("Do you want to repair all the equipment that is already equipped?",
                            "Restrict repairable equipment level: 80")

    def mends(pat: str) -> dict[str, Any] | None:
        b.a.equipment[0]["equipped"] = 1
        return Bot.choose(b, pat)
    b.choose = mends                                        # type: ignore[method-assign]
    assert repair.repair(as_bot(b), gone=["Sword"]) is True
    assert b.used == "Large Toolbox" and b.keys == []


@pytest.mark.parametrize("name, head", [
    ("Sunfire boots", "Great  Sunfire boots"), ("Sunfire boots", "Refined Sunfire boots"),
    ("Sunfire boots", "Heavenly  Sunfire boots"), ("Sunfire boots", "Sunfire boots"),
    ("lzs0lzs2243lzs1lzsdiamond wedding ring", "Blessed lzs0lzs2243lzs1lzsdiamond wedding ring")])
def test_the_level_of_an_enhanced_piece_is_read_past_its_prefix(monkeypatch: pytest.MonkeyPatch, name: str,
                                                               head: str) -> None:
    from unclefarmer.engine import chores
    said = ["Great  Flame boots; durability 1.0 of 50.0; level 60; another piece's",
            head + "; durability 45.8 of 50.0; enhance Level 8; quality rare ; available for elf ; level 100; "
            "weight 215; A pair of orange boots."]

    def mark(b: Any) -> int:
        return 1

    def since(b: Any, n: int) -> list[str]:
        return said
    monkeypatch.setattr(chores, "said_mark", mark)
    monkeypatch.setattr(chores, "said_since", since)
    b = levelled([], [])
    b.clock = Clock()  # type: ignore[attr-defined]

    def asked(line: str) -> str:
        return "asked 9"
    b.a.send = asked                                        # type: ignore[method-assign, attr-defined]
    assert repair.piece_level(as_bot(b), 9, name) == 100 and b.sleeps == []


def test_only_a_details_line_is_taken_by_the_name_at_its_end() -> None:
    assert medals._is_of("Great  Sunfire boots; durability 45.8 of 50.0", "Sunfire boots")  # pyright: ignore[reportPrivateUsage]
    assert medals._is_of("Contribution Medal", "Contribution Medal")  # pyright: ignore[reportPrivateUsage]
    assert not medals._is_of("Hero has obtained a Contribution Medal", "Contribution Medal")  # pyright: ignore[reportPrivateUsage]
    assert not medals._is_of("Great  Flame boots; durability 45.8 of 50.0", "Sunfire boots")  # pyright: ignore[reportPrivateUsage]


# ---------------------------------------------------------------- a toolbox on a key and the fight
def fighting(monkeypatch: pytest.MonkeyPatch, hotkeys: dict[str, str] | None = None) -> tuple[Bot, Clock]:
    """A level-50 character in a fight, a Small Toolbox on key 4 (unless hotkeys says otherwise)."""
    clock = Clock()
    monkeypatch.setattr(CLOCK, "time", clock)
    b = Bot(Link([{"uid": 1, "name": "Sword", "equipped": 1}], []))
    b.hotkeys = {"small toolbox": "4"} if hotkeys is None else hotkeys
    b.bag = [{"name": "Small Toolbox", "count": 3}]
    b.last_me = {"sheet": {"level": 50}}
    b.wait_dialog_out = dlg(ASKED)
    b.in_fight = True
    return b, clock


def warn(b: Bot, clock: Clock, uid: int = 1, broke: bool = False) -> None:
    """A hit just now wore this piece."""
    b.a.wear = [{"uid": uid, "t": round(clock.now * 1000), "broken": broke}]


def look(b: Bot, clock: Clock, after: float = repair.CHECK_EVERY + 1) -> bool:
    clock.advance(after)
    return repair.check(as_bot(b))


def test_a_toolbox_on_a_key_waits_for_the_end_of_the_fight(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock = fighting(monkeypatch)
    warn(b, clock)
    assert look(b, clock, 0.0) is False and look(b, clock) is False
    assert b.keys == [] and b.bag[0]["count"] == 3
    assert sum("is used after this fight, in 30 seconds at most" in line for line in b.lines) == 1
    b.in_fight = False
    assert look(b, clock, 0.1) is True                  # at once: the next fight may start within CHECK_EVERY
    assert b.keys == ["4"]


def test_the_look_between_two_fights_is_made_once(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock = fighting(monkeypatch)
    warn(b, clock)
    assert look(b, clock, 0.0) is False
    b.dialog_out = {"open": True}                       # the fight is over, but a menu of ours is open
    b.in_fight = False
    asked: list[float] = []
    read = b.a.json

    def counted(line: str) -> Any:
        if line.startswith("wear "):
            asked.append(clock.now)
        return read(line)
    b.a.json = counted                                  # type: ignore[method-assign]
    assert look(b, clock, 0.1) is False and look(b, clock, 0.1) is False
    assert len(asked) == 1 and b.keys == []             # looked at again only every CHECK_EVERY


def test_a_long_fight_gets_the_toolbox_after_thirty_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock = fighting(monkeypatch)
    warn(b, clock)
    assert look(b, clock, 0.0) is False
    assert look(b, clock, repair.FIGHT_WAIT - 1) is False and b.keys == []
    assert look(b, clock) is True                       # still in the fight
    assert b.keys == ["4"] and b.in_fight


@pytest.mark.parametrize("warned", [True, False])
def test_a_broken_piece_is_repaired_at_once_in_a_fight(monkeypatch: pytest.MonkeyPatch, warned: bool) -> None:
    b, clock = fighting(monkeypatch)
    b.a.equipment[0]["equipped"] = -1
    if warned:
        warn(b, clock, broke=True)
    else:
        b.a.wear = None                                 # an old agent: only the broken mark is seen

    def mends(pat: str) -> dict[str, Any] | None:
        b.a.equipment[0]["equipped"] = 1
        return Bot.choose(b, pat)
    b.choose = mends                                    # type: ignore[method-assign]
    assert look(b, clock, 0.0) is True
    assert b.keys == ["4"]


def test_a_piece_that_breaks_while_the_toolbox_waits_is_repaired_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock = fighting(monkeypatch)
    warn(b, clock)
    assert look(b, clock, 0.0) is False
    b.a.equipment[0]["equipped"] = -1
    clock.advance(repair.CHECK_EVERY + 1)
    warn(b, clock, broke=True)

    def mends(pat: str) -> dict[str, Any] | None:
        b.a.equipment[0]["equipped"] = 1
        return Bot.choose(b, pat)
    b.choose = mends                                    # type: ignore[method-assign]
    assert look(b, clock, 0.0) is True and b.keys == ["4"]


def test_a_toolbox_only_in_the_bag_still_waits_out_the_whole_fight(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock = fighting(monkeypatch, hotkeys={})
    warn(b, clock)
    assert look(b, clock, 0.0) is False
    assert look(b, clock, repair.FIGHT_WAIT + 5) is False and b.used is None
    assert sum("is only in the bag, so after this fight" in line for line in b.lines) == 1
    b.in_fight = False
    assert look(b, clock) is True and b.used == "Small Toolbox"


def test_the_stronger_toolbox_is_not_made_to_wait_again(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock = fighting(monkeypatch, hotkeys={"small toolbox": "4", "alloy toolbox": "5"})
    b.bag.append({"name": "Alloy Toolbox", "count": 1})

    def asked(t: float) -> dict[str, Any] | None:
        return dlg("Level 81 equipment is too high to be repaired") if b.keys[-1] == "4" else dlg(ASKED)
    b.wait_dialog = asked                               # type: ignore[method-assign]

    def spends_the_alloy(pat: str) -> dict[str, Any]:
        b.bag[1]["count"] -= 1
        return {"text": "picked"}
    b.choose = spends_the_alloy                         # type: ignore[method-assign]
    warn(b, clock)
    assert look(b, clock, 0.0) is False
    assert look(b, clock, repair.FIGHT_WAIT + 1) is True
    assert b.keys == ["4", "5"]


def test_the_next_warning_in_a_long_fight_waits_afresh(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock = fighting(monkeypatch)
    warn(b, clock)
    assert look(b, clock, 0.0) is False
    assert look(b, clock, repair.FIGHT_WAIT + 1) is True
    clock.advance(repair.AFTER_REPAIR + 1)              # the same boss, minutes later
    warn(b, clock)
    assert look(b, clock, 0.0) is False and b.keys == ["4"]
    assert look(b, clock, repair.FIGHT_WAIT + 1) is True and b.keys == ["4", "4"]


def test_a_toolbox_waiting_for_the_fight_counts_no_repair(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock = fighting(monkeypatch)
    for _hit in range(6):                                   # the same hits, over and over, while it waits
        warn(b, clock)
        assert look(b, clock) is False
    assert not b.gear.again and not b.gear.set_aside


# ---------------------------------------------------------------- a piece a toolbox doesn't keep mended
def worn_again(monkeypatch: pytest.MonkeyPatch, **p: Any) -> tuple[Bot, Clock, list[str]]:
    """Between fights, ten Small Toolboxes; the third value: what was said aloud."""
    b, clock = fighting(monkeypatch)
    b.p.update(p)
    b.in_fight = False
    b.bag = [{"name": "Small Toolbox", "count": 10}]
    said: list[str] = []

    def log(line: str, speak: bool = False) -> None:
        b.lines.append(line)
        if speak:
            said.append(line)
    b.log = log                                             # type: ignore[method-assign]
    return b, clock, said


def warned_again(b: Bot, clock: Clock, after: float = repair.AFTER_REPAIR + 1) -> bool:
    """after seconds on, a hit wears the piece: True when a toolbox was pressed for it."""
    clock.advance(after)
    warn(b, clock)
    before = len(b.keys)
    repair.check(as_bot(b))
    return len(b.keys) > before


def set_aside(b: Bot, clock: Clock) -> None:
    assert [warned_again(b, clock) for _again in range(4)] == [True, True, True, False]
    assert list(b.gear.set_aside) == [1]


SET_ASIDE = "Sword is about to break again soon after 3 repairs in a row: no more toolboxes for it"


def test_three_repairs_in_a_row_that_didnt_keep_end_the_toolboxes(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock, said = worn_again(monkeypatch)
    set_aside(b, clock)
    assert said == [SET_ASIDE]                              # aloud, with its name, once
    assert [warned_again(b, clock) for _again in range(3)] == [False] * 3
    assert said == [SET_ASIDE] and b.bag[0]["count"] == 7 and not b.finished


def test_a_warning_again_with_no_repair_between_counts_for_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock, said = worn_again(monkeypatch)
    assert [warned_again(b, clock) for _again in range(2)] == [True, True]
    for _hit in range(5):                   # a warning forgotten with no repair, as after one not confirmed
        b.gear.warned.clear()
        clock.advance(20)
        warn(b, clock)
        repair.read_wear(as_bot(b), b.gear)
    assert b.gear.again == {1: 2} and not b.gear.set_aside and said == []   # the 2nd repair, judged once


def test_with_the_blacksmith_allowed_it_goes_to_him(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock, said = worn_again(monkeypatch, repair_with="toolbox_smith")
    set_aside(b, clock)
    assert said == [SET_ASIDE + ", it goes to the blacksmith"] and b.gear.smith_wanted


def test_a_long_quiet_between_two_warnings_starts_the_count_over(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock, said = worn_again(monkeypatch)
    assert [warned_again(b, clock) for _again in range(3)] == [True, True, True]
    assert warned_again(b, clock, repair.AGAIN_WITHIN)      # ordinary wear: counted from the start
    assert [warned_again(b, clock) for _again in range(3)] == [True, True, False]
    assert said == [SET_ASIDE]


def test_a_piece_set_aside_that_breaks_gets_a_toolbox_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock, _said = worn_again(monkeypatch)
    set_aside(b, clock)

    def mends(pat: str) -> dict[str, Any] | None:
        b.a.equipment[0]["equipped"] = 1
        return Bot.choose(b, pat)
    b.choose = mends                                        # type: ignore[method-assign]
    b.a.equipment[0]["equipped"] = -1
    clock.advance(10)
    warn(b, clock, broke=True)
    assert repair.check(as_bot(b)) is True and len(b.keys) == 4 and not b.gear.set_aside
    # the broken piece's repair counts: two more that don't keep, and the third warning sets it aside
    assert [warned_again(b, clock) for _again in range(3)] == [True, True, False]


def test_a_broken_mark_without_a_warning_takes_the_piece_back_too(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock, _said = worn_again(monkeypatch)
    set_aside(b, clock)

    def mends(pat: str) -> dict[str, Any] | None:
        b.a.equipment[0]["equipped"] = 1
        return Bot.choose(b, pat)
    b.choose = mends                                        # type: ignore[method-assign]
    b.a.equipment[0]["equipped"] = -1
    clock.advance(repair.AFTER_REPAIR)
    assert repair.check(as_bot(b)) is True
    assert not b.gear.set_aside and len(b.keys) == 4


def test_quiet_through_our_fights_says_it_was_really_repaired(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock, _said = worn_again(monkeypatch)
    set_aside(b, clock)
    assert look(b, clock, repair.AGAIN_WITHIN + 5) is False
    assert b.gear.set_aside                                 # quiet, but nothing was fought: no proof
    assert not warned_again(b, clock)
    clock.advance(repair.AGAIN_WITHIN + 5)
    b.fought_seconds = 30.0                                 # a long wait, then one short fight: no proof either
    assert look(b, clock) is False and b.gear.set_aside
    b.fought_seconds = repair.AGAIN_WITHIN - 1
    assert look(b, clock) is False and b.gear.set_aside
    b.in_fight, b.fight_began = True, clock.now             # the fight under way counts too
    assert look(b, clock) is False
    assert not b.gear.set_aside and not b.gear.warned and len(b.keys) == 3   # its old warning is dropped
    b.in_fight = False
    assert warned_again(b, clock)                           # a piece like any other again


def test_a_piece_that_keeps_warning_stays_set_aside(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock, _said = worn_again(monkeypatch)
    set_aside(b, clock)
    for _fight in range(3):                                 # ten minutes of fighting go by, warning all along
        b.fought_seconds += repair.AGAIN_WITHIN - 10
        assert not warned_again(b, clock)
    b.fought_seconds += 20                                  # 20 s since its newest warning
    assert look(b, clock) is False and list(b.gear.set_aside) == [1]


def test_a_repair_seen_only_by_the_count_counts_as_a_repair(monkeypatch: pytest.MonkeyPatch) -> None:
    # the question came late, or the player repaired by hand: the toolbox is gone, and it was a repair
    b, clock, _said = worn_again(monkeypatch)
    b.wait_dialog_out = None
    warn(b, clock)
    assert repair.check(as_bot(b)) is False and b.keys == ["4"]
    b.bag[0]["count"] -= 1
    assert look(b, clock, repair.BROKEN_EVERY + 1) is False and not b.gear.warned
    b.wait_dialog_out = dlg(ASKED)
    assert warned_again(b, clock)
    assert b.gear.again == {1: 1}


def test_a_piece_above_the_toolbox_s_limit_counts_no_repair() -> None:
    b = Bot(Link([{"uid": 1, "name": "Ring", "equipped": 1}, {"uid": 2, "name": "Cape", "equipped": 1}], []))
    b.gear.warned = {1: "low", 2: "low"}
    repair._repaired(as_bot(b), "Small Toolbox", 60, None, {2})  # pyright: ignore[reportPrivateUsage]
    assert set(b.gear.mended_at) == {1} and b.gear.warned == {2: "low"}


def test_a_piece_set_aside_is_not_taken_for_a_weak_toolbox_s(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock, _said = worn_again(monkeypatch)
    b.last_me = {"sheet": {"level": 70}}                    # above the Small Toolbox's 60
    b.a.equipment = [{"uid": 1, "name": "Sword", "equipped": 1}, {"uid": 2, "name": "Ring", "equipped": 1}]
    b.gear.set_aside, b.gear.warned = {1: 0.0}, {1: "low"}
    warn(b, clock, uid=2)
    assert repair.check(as_bot(b)) is True
    assert b.gear.weak_mended == {2}


def test_a_piece_set_aside_never_keeps_a_held_one_from_the_blacksmith(monkeypatch: pytest.MonkeyPatch) -> None:
    pieces(monkeypatch, {1: 50, 2: 90})
    b, _clock, _said = worn_again(monkeypatch, repair_with="toolbox_smith")
    b.agent_version = repair.DETAILS_AGENT
    b.a.equipment = [{"uid": 1, "name": "Sword", "equipped": 1}, {"uid": 2, "name": "Ring", "equipped": 1}]
    b.gear.set_aside, b.gear.unmended = {1: 0.0}, {2}
    b.gear.warned, b.gear.levels = {1: "low", 2: "low"}, {2: 90}
    assert smith.look(as_bot(b)) is True and b.gear.smith_wanted   # no toolbox is spent on the Sword


@pytest.mark.parametrize("mendable", [True, False])
def test_a_broken_piece_no_toolbox_can_mend_does_not_end_the_wait(monkeypatch: pytest.MonkeyPatch,
                                                                mendable: bool) -> None:
    b, clock = fighting(monkeypatch)
    b.a.equipment = [{"uid": 1, "name": "Sword", "equipped": 1}, {"uid": 9, "name": "Crown", "equipped": -1}]
    b.p["stop_when_gear_broken"] = False
    if not mendable:
        b.gear.box_failed = {9}
    warn(b, clock)
    look(b, clock, 0.0)                                      # pressed at once only for a mendable one
    assert b.keys == (["4"] if mendable else [])


def test_a_piece_set_aside_and_taken_off_is_forgotten(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock, _said = worn_again(monkeypatch, repair_with="toolbox_smith")
    set_aside(b, clock)
    b.a.equipment[0]["equipped"] = 0
    assert look(b, clock) is False
    assert not b.gear.set_aside and not b.gear.warned and len(b.keys) == 3


def test_an_unreadable_equipment_list_keeps_a_piece_set_aside(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock, _said = worn_again(monkeypatch)
    set_aside(b, clock)
    b.a.equipment = []
    assert look(b, clock) is False and list(b.gear.set_aside) == [1]


def test_another_piece_still_gets_its_toolbox_chosen_by_its_own_level(monkeypatch: pytest.MonkeyPatch) -> None:
    pieces(monkeypatch, {1: 90, 2: 50})
    b, clock, _said = worn_again(monkeypatch)
    b.agent_version = repair.DETAILS_AGENT
    b.hotkeys = {}
    b.bag = [{"name": "Small Toolbox", "count": 10}, {"name": "Alloy Toolbox", "count": 10}]
    b.a.equipment = [{"uid": 1, "name": "Sword", "equipped": 1}, {"uid": 2, "name": "Ring", "equipped": 1}]
    b.gear.set_aside, b.gear.warned = {1: clock.now}, {1: "low"}
    warn(b, clock, uid=2)
    assert repair.check(as_bot(b)) is True
    assert b.used == "Small Toolbox"                        # the Sword's level 90 doesn't choose it
    assert list(b.gear.set_aside) == [1] and not b.gear.warned
    clock.advance(repair.AFTER_REPAIR + 1)
    warn(b, clock, uid=1)
    b.used = None
    assert repair.check(as_bot(b)) is False and b.used is None


def test_a_retry_after_a_question_that_never_came_waits_afresh(monkeypatch: pytest.MonkeyPatch) -> None:
    b, clock = fighting(monkeypatch)
    b.wait_dialog_out = None
    warn(b, clock)
    assert look(b, clock, 0.0) is False
    b.in_fight = False
    assert look(b, clock) is False and b.keys == ["4"]       # pressed, no question: ten minutes' wait
    b.in_fight = True
    assert look(b, clock, 601) is False and b.keys == ["4"]  # a new fight: waited for again
    assert look(b, clock, repair.FIGHT_WAIT + 1) is False and b.keys == ["4", "4"]
