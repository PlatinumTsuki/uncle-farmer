# pyright: reportArgumentType=false, reportAttributeAccessIssue=false, reportUnknownLambdaType=false, reportUnknownMemberType=false, reportUnknownVariableType=false
"""Lines the window says by itself (a chain or a transfer that stops on its own, a schedule file that can't be
written, a run that can't carry on) follow the box "Speak important events with NVDA"; the answer to the
player's own Stop is always spoken."""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
from typing import Any

from unclefarmer.gui.mainparts import carryon, chain, scheduling, transfer


class Window:
    """What these parts use of the main window, and what was said (text, event)."""

    def __init__(self) -> None:
        self.said: list[tuple[str, bool]] = []
        self.chain_state: Any = object()
        self.chain_timer = None
        self.transfer_job: Any = SimpleNamespace(stop=SimpleNamespace(set=lambda: None))
        self.transfer_timer = None
        self.updating = False
        self.destroyed = False
        self.start_scheduled = None

    def say(self, text: str, run: Any = None, event: bool = False) -> None:
        self.said.append((text, event))

    def shutdown_if_idle(self) -> None:
        pass


def test_a_chain_that_stops_by_itself_is_an_event_and_the_players_stop_is_not() -> None:
    w = Window()
    chain.ChainMixin.cancel_chain(w, "The character chain stopped: another bot is running in its game.")
    assert w.said == [("The character chain stopped: another bot is running in its game.", True)]
    w = Window()
    chain.ChainMixin.cancel_chain(w)
    assert w.said == [("The character chain stopped.", False)]


def test_a_transfer_that_stops_by_itself_is_an_event_and_the_players_stop_is_not() -> None:
    w = Window()
    transfer.TransferMixin.cancel_transfer(w, "The arnebia transfer stopped: its game isn't running any more.")
    assert w.said == [("The arnebia transfer stopped: its game isn't running any more.", True)]
    w = Window()
    transfer.TransferMixin.cancel_transfer(w)
    assert w.said == [("The arnebia transfer stopped.", False)]


class Unwritable:
    def tick(self, now: Any, start: Any) -> list[Any]:
        raise OSError("read-only")

    def ended(self, *a: Any) -> None:
        raise OSError("read-only")


def test_a_schedule_file_that_can_t_be_written_is_an_event_each_time() -> None:
    w = Window()
    w.scheduler = Unwritable()         
    w.now = lambda: dt.datetime(2026, 1, 5, 6, 30)     
    scheduling.SchedulingMixin.schedule_tick(w)       
    assert len(w.said) == 1 and "Couldn't save the schedules" in w.said[0][0] and w.said[0][1]
    run = SimpleNamespace(schedule=("a1", "stamp"), failed=False, ended_by_itself=True, tally=None)
    w.said.clear()
    scheduling.SchedulingMixin.schedule_ended(w, run, "done")      
    assert len(w.said) == 1 and "Couldn't save the schedules" in w.said[0][0] and w.said[0][1]


def test_a_run_that_can_t_carry_on_is_an_event_and_the_players_stop_is_not() -> None:
    w = Window()
    w.clock = SimpleNamespace(time=lambda: 10_000.0)    
    w.carry_queue = [("Hero", {}, ("plan", "Wolves"), 0.0)] 
    w.carry_timer = None                                 
    w.carry_one = lambda key, row, item: "its game is busy" 
    w.item_label = lambda item: item[1]                  
    carryon.CarryOnMixin.carry_tick(w)                   
    assert len(w.said) == 1 and "Couldn't carry on" in w.said[0][0] and w.said[0][1]
    w = Window()
    w.carry_queue = [("Hero", {}, ("plan", "Wolves"), 0.0)] 
    w.item_label = lambda item: item[1]                  
    assert carryon.CarryOnMixin.cancel_carry_on(w)       
    assert len(w.said) == 1 and "won't carry on" in w.said[0][0] and not w.said[0][1]
