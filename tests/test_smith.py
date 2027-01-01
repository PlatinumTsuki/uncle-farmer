"""Repairing at a city blacksmith when no toolbox can (engine/smith.py, and the decision in repair.py)."""

from __future__ import annotations

import threading
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import Clock, as_bot

from unclefarmer import settings, stats
from unclefarmer.engine import chores, follow, menus, repair, smith, town, transfer
from unclefarmer.engine.bot import Stopped
from unclefarmer.engine.botparts import travel as travel_part
from unclefarmer.engine.botparts.base import DayOver, LosingFight, Respawned
from unclefarmer.engine.botparts.farming import FarmingMixin

FIELD = 5281          # an ordinary farming map
DUNGEON = 1792        # White Bone Cave: the game moves us out
CLOSED = 1538         # no way out on foot, and nothing takes us out


class Smithy:
    """A character and a blacksmith: the worn pieces, the money, his menus and what he says."""

    def __init__(self, pieces: dict[int, tuple[str, int]], money: int = 50000) -> None:
        self.worn = {uid: {"uid": uid, "name": name, "equipped": worn} for uid, (name, worn) in pieces.items()}
        self.listed = set(self.worn)            # what his repair list shows
        self.money = money
        self.menu: str | None = None            # None, "npc", "list", or ("ask", uid)
        self.asking = 0
        self.said: list[str] = []
        self.chosen: list[tuple[int, ...]] = []
        self.opens = True                       # the list comes when asked for
        self.question = "Are you sure you want to repair this equipment?"
        self.mends = True
        self.wear: list[dict[str, Any]] = []    # the game's warnings, as the agent gives them
        self.old_agent = False                  # an agent that knows no warnings
        self.cost = "cost 1000 Arnebia"         # the price part of each row of his list

    def row(self, uid: int) -> dict[str, Any]:
        """A row of his repair list, as recorded in the game."""
        name = str(self.worn[uid]["name"]) if uid in self.worn else "?"
        options = [name + ";rare ", "Durability 12.0 of 50.0", *([self.cost] if self.cost else [])]
        return {"cmd": [1, uid], "f": "Are you sure you want to repair this equipment?", "options": options}

    def top(self) -> dict[str, Any] | None:
        rows: list[list[dict[str, Any]]]
        if self.menu == "npc":
            rows = [[{"cmd": [1]}], [{"cmd": [2]}], [{"cmd": [3]}]]
        elif self.menu == "list":
            rows = [[self.row(uid)] for uid in sorted(self.listed)]
        elif self.menu == "ask":
            rows = [[{"text": self.question}], [{"cmd": [-1]}], [{"cmd": [-2]}]]
        else:
            return None
        return {"rows": rows, "sig": len(self.chosen) * 10 + len(self.menu), "menu": self.menu}   # a new menu, a new sig

    def choose(self, cmd: tuple[int, ...]) -> None:
        self.chosen.append(cmd)
        if cmd == (1,):
            if self.listed and self.opens:
                self.menu = "list"
            elif not self.listed:
                self.said.append("No repairable equipment")
        elif len(cmd) == 2:
            self.menu, self.asking = "ask", cmd[1]
        elif cmd == (-1,):
            if self.mends:
                self.listed.discard(self.asking)
                self.worn[self.asking]["equipped"] = 1
                self.money -= int(self.cost.split()[1])
            self.menu = "list" if self.listed else None
            if not self.listed:
                self.said.append("No repairable equipment")


class Bot:
    def __init__(self, shop: Smithy, **p: Any) -> None:
        self.shop = shop
        # (no arnebia reserve unless a test sets one: the others are about the fee and the money)
        self.p: dict[str, Any] = {**settings.PROFILE_DEFAULTS, "gem_keep_arnebia": 0, **p}
        self.gear = repair.Gear()
        self.clock = Clock()
        self.clock.sleep(1000.0)
        self.stop_event = threading.Event()
        self.lines: list[str] = []
        self.here = FIELD
        self.visits = 0
        self.finished = False
        self.in_fight = self.held = self.repairing = self.finishing = False
        self.walk_only = self.coming = False
        self.tools: list[tuple[str, str | None, int]] = []
        self.last_me = {"sheet": {"level": 90}}
        self.a = SimpleNamespace(json=self._json)
        self.following: str | None = None
        self.went: list[Any] = []
        self.deaths = 0

    def me(self) -> dict[str, Any]:
        return {"x": 12, "y": 34}

    def travel(self, dst: int, cell: Any = None) -> None:
        self.went.append((dst, cell))

    def _json(self, line: str) -> Any:
        if line == "mem equipment":
            return [dict(r) for r in self.shop.worn.values()]
        return {} if self.shop.old_agent else {"wear": [dict(w) for w in self.shop.wear]}

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)

    def map_id(self) -> int:
        return self.here

    def timed(self, phase: str) -> Any:
        return nullcontext()

    def sleep(self, seconds: float) -> None:
        self.clock.sleep(seconds)

    def dialog(self) -> dict[str, Any]:
        return {"open": self.shop.menu is not None, "top": self.shop.top()}

    def close_dialogs(self) -> bool:
        self.shop.menu = None
        return True

    def talk(self, name: str) -> bool:
        self.shop.menu = "npc"
        return True

    def set_modes(self) -> None:
        pass

    def finish(self) -> None:
        self.finished = True

    def bag_rows(self) -> list[dict[str, Any]]:
        return [{"name": name, "count": n} for name, _key, n in self.tools]

    def hotkey_of(self, name: str) -> str | None:
        return None

    @staticmethod
    def entry_texts(e: dict[str, Any]) -> list[str]:
        more: list[str] = e.get("options") or []
        return [str(t) for t in [e.get("text"), e.get("f"), *more] if t]


@pytest.fixture(autouse=True)
def game(monkeypatch: pytest.MonkeyPatch) -> None:
    def visit(b: Any, role: str, candidates: Any = None, back_to: Any = None) -> str:
        b.visits += 1
        b.shop.menu = "npc"
        return "Smith Ann"

    def choose_at(b: Any, top: dict[str, Any], row: int, col: int) -> bool:
        b.shop.choose(tuple(top["rows"][row][col]["cmd"]))
        return True

    def money(b: Any) -> int:
        return b.shop.money

    def mark(b: Any) -> int:
        return len(b.shop.said)

    def since(b: Any, n: int) -> list[str]:
        return b.shop.said[n:]

    def reading(b: Any, force: bool = False) -> None:
        pass
    monkeypatch.setattr(town, "visit", visit)
    monkeypatch.setattr(menus, "choose_at", choose_at)
    monkeypatch.setattr(transfer, "arnebia", money)
    monkeypatch.setattr(chores, "said_mark", mark)
    monkeypatch.setattr(chores, "said_since", since)
    monkeypatch.setattr(stats, "reading", reading)


def wanting(shop: Smithy, warned: dict[int, str] | None = None, **p: Any) -> Bot:
    """A bot that found no toolbox for these pieces."""
    bot = Bot(shop, **p)
    bot.gear.warned = dict(warned or {})
    assert smith.ask(as_bot(bot))
    return bot


def test_repairs_only_the_warned_and_broken_pieces_by_uid_not_name() -> None:
    shop = Smithy({1: ("Ring", 1), 2: ("Ring", 1), 3: ("Sword", -1), 4: ("Cape", 1)})
    bot = wanting(shop, {2: "low"})
    assert smith.trip(as_bot(bot)) is True
    assert [c for c in shop.chosen if len(c) == 2] == [(1, 3), (1, 2)]          # the broken one first
    assert shop.money == 48000 and bot.gear.spent == 2000
    assert not bot.gear.smith_wanted and not bot.gear.warned and bot.visits == 1
    assert any("(2000 arnebia)" in line for line in bot.lines)
    assert not smith.trip(as_bot(bot))                                          # nothing more to do


def test_the_last_piece_is_proved_by_nothing_left() -> None:
    shop = Smithy({3: ("Sword", -1)})
    bot = wanting(shop)
    assert smith.trip(as_bot(bot)) and shop.worn[3]["equipped"] == 1 and not bot.gear.stuck


def test_a_warned_piece_not_on_the_list_is_forgotten_and_brings_no_second_trip() -> None:
    shop = Smithy({1: ("Ring", 1), 2: ("Cape", 1)})
    shop.listed = {2}
    bot = wanting(shop, {1: "low"})
    assert smith.trip(as_bot(bot))
    assert not bot.gear.warned and not bot.gear.smith_wanted
    bot.gear.warned = {1: "low"}                                               # warned again
    assert not smith.ask(as_bot(bot))
    assert not bot.gear.smith_wanted and not smith.trip(as_bot(bot)) and bot.visits == 1


@pytest.mark.parametrize("ticked", [True, False])
def test_a_broken_piece_not_on_the_list(ticked: bool) -> None:
    shop = Smithy({1: ("Sword", -1), 2: ("Cape", 1)})
    shop.listed = {2}
    bot = wanting(shop, stop_when_gear_broken=ticked)
    if ticked:
        with pytest.raises(Stopped) as raised:
            smith.trip(as_bot(bot))
        assert raised.value.gear_broken and raised.value.final and bot.finished
        assert any("neither a toolbox nor the blacksmith could repair it" in line for line in bot.lines)
    else:
        assert smith.trip(as_bot(bot)) and not bot.finished
    assert not smith.ask(as_bot(bot))                       # given up: no toolbox left is then the old stop
    assert bot.visits == 1


def test_no_money_no_trip() -> None:
    shop = Smithy({1: ("Ring", 1)}, money=999)
    bot = wanting(shop, {1: "low"})
    assert smith.trip(as_bot(bot)) is False and bot.visits == 0
    assert any("not enough arnebia" in line for line in bot.lines)
    assert bot.gear.smith_wanted and not smith.trip(as_bot(bot))                # not before the wait
    shop.money = 5000
    bot.clock.sleep(smith.RETRY)
    assert smith.trip(as_bot(bot)) and shop.money == 4000


def test_money_that_runs_out_mends_the_broken_piece_first_then_stops_for_the_other_broken_one() -> None:
    shop = Smithy({1: ("Sword", -1), 2: ("Cape", -1)}, money=1500)
    bot = wanting(shop)
    with pytest.raises(Stopped):
        smith.trip(as_bot(bot))
    assert shop.money == 500 and bot.gear.spent == 1000 and shop.worn[1]["equipped"] == 1


def test_a_menu_that_never_comes_is_asked_three_times_and_the_trips_are_not_for_ever() -> None:
    shop = Smithy({1: ("Ring", 1)})
    shop.opens = False
    bot = wanting(shop, {1: "low"})
    for trip in range(smith.MISSES):
        assert smith.trip(as_bot(bot))
        assert shop.chosen.count((1,)) == smith.ASKS * (trip + 1)
        bot.clock.sleep(smith.RETRY)
    assert not bot.gear.smith_wanted and not smith.trip(as_bot(bot)) and bot.visits == smith.MISSES


@pytest.mark.parametrize("question", ["Spend 5 diamonds to repair this equipment?", "Do you want to sell it?"])
def test_another_question_is_never_confirmed(question: str) -> None:
    shop = Smithy({1: ("Ring", 1)})
    shop.question = question
    bot = wanting(shop, {1: "low"})
    assert smith.trip(as_bot(bot))
    assert (-1,) not in shop.chosen and shop.money == 50000 and not bot.gear.smith_wanted


def test_still_listed_after_confirming_is_not_a_repair() -> None:
    shop = Smithy({1: ("Ring", 1), 2: ("Cape", 1)})
    shop.mends = False
    bot = wanting(shop, {1: "low"})
    assert smith.trip(as_bot(bot))
    assert bot.gear.warned == {1: "low"} and bot.gear.spent == 0 and not bot.gear.smith_wanted


@pytest.mark.parametrize("what", ["in_fight", "held", "repairing", "finishing", "coming"])
def test_not_the_moment(what: str) -> None:
    bot = wanting(Smithy({1: ("Sword", -1)}))
    setattr(bot, what, True)
    assert not smith.trip(as_bot(bot)) and bot.visits == 0 and bot.gear.smith_wanted
    setattr(bot, what, False)
    assert smith.trip(as_bot(bot))


def test_from_a_dungeon_the_trip_waits_and_nothing_stops() -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}))
    bot.here = DUNGEON
    repair._cannot_repair(as_bot(bot))  # pyright: ignore[reportPrivateUsage]
    assert bot.gear.smith_wanted and not bot.gear.stuck and not smith.trip(as_bot(bot))
    bot.here = FIELD
    assert smith.trip(as_bot(bot))


def test_on_a_closed_map_nothing_takes_us_out_of_the_stop_stays_as_it_was() -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}))
    bot.here = CLOSED
    assert not smith.ask(as_bot(bot))
    repair._cannot_repair(as_bot(bot))  # pyright: ignore[reportPrivateUsage]
    assert bot.gear.stuck and not bot.gear.smith_wanted


@pytest.mark.parametrize("what", ["player_here", "keyboard_tool", "check_only", "dying_on_purpose"])
def test_runs_that_never_go_to_a_blacksmith(what: str) -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}))
    setattr(bot, what, True)
    assert not smith.usable(as_bot(bot)) and not smith.ask(as_bot(bot))


@pytest.mark.parametrize("value", ["toolbox", "off", "something new"])
def test_only_the_new_choice_goes(value: str) -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}), repair_with=value)
    assert not smith.ask(as_bot(bot)) and not smith.look(as_bot(bot))


def test_no_toolbox_asks_for_him_instead_of_stopping() -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}))
    assert repair.repair(as_bot(bot), ["Sword"]) is False
    assert bot.gear.smith_wanted and not bot.finished


def test_a_toolbox_bought_meanwhile_is_used_instead() -> None:
    bot = wanting(Smithy({1: ("Sword", -1)}))
    bot.gear.failed_at = bot.clock.time()
    bot.tools = [("Alloy Toolbox", None, 1)]
    assert not smith.trip(as_bot(bot))
    assert bot.visits == 0 and not bot.gear.smith_wanted and bot.gear.failed_at == 0.0


def test_a_piece_that_breaks_is_seen_to_at_once() -> None:
    shop = Smithy({1: ("Ring", 1)})
    bot = wanting(shop, {1: "low"})
    bot.gear.failed_at = bot.gear.smith_failed_at = bot.clock.time()
    assert not smith.look(as_bot(bot)) and bot.gear.failed_at
    shop.worn[1]["equipped"] = -1
    assert not smith.look(as_bot(bot))
    assert bot.gear.failed_at == 0.0 and bot.gear.smith_failed_at == 0.0


def test_a_piece_a_weak_toolbox_mended_goes_to_him_when_it_warns_again() -> None:
    bot = Bot(Smithy({1: ("Ring", 1)}))
    smith.mended(as_bot(bot), weak={1})
    bot.tools = [("Small Toolbox", None, 3)]
    assert not smith.look(as_bot(bot))                     # not warned yet
    bot.gear.warned = {1: "low"}
    assert smith.look(as_bot(bot)) and bot.gear.smith_wanted
    assert smith.trip(as_bot(bot)) and not bot.gear.weak_mended
    bot.gear.warned, bot.tools = {1: "low"}, [("Alloy Toolbox", None, 1)]
    bot.gear.weak_mended = {1}
    assert not smith.look(as_bot(bot))                     # a toolbox that covers the level: it is used


@pytest.mark.parametrize("flag", ["final", "asked", "stay", "gear_broken"])
def test_the_run_s_own_stop_on_the_way_is_passed_on(monkeypatch: pytest.MonkeyPatch, flag: str) -> None:
    stop = Stopped("why")
    setattr(stop, flag, True)

    def visit(*_a: Any, **_k: Any) -> str:
        raise stop
    monkeypatch.setattr(town, "visit", visit)
    bot = wanting(Smithy({1: ("Ring", 1)}), {1: "low"})
    with pytest.raises(Stopped) as raised:
        smith.trip(as_bot(bot))
    assert raised.value is stop and not bot.repairing and bot.gear.smith_wanted


def dying(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Every way to the blacksmith ends in a death; returns one entry per way walked."""
    ways: list[int] = []

    def visit(*_a: Any, **_k: Any) -> str:
        ways.append(1)
        raise Respawned()
    monkeypatch.setattr(town, "visit", visit)
    return ways


def test_a_death_on_the_way_is_a_failed_try_not_walked_again_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    ways = dying(monkeypatch)
    bot = wanting(Smithy({1: ("Ring", 1)}), {1: "low"})
    with pytest.raises(Respawned):
        smith.trip(as_bot(bot))
    assert bot.gear.smith_wanted and not bot.repairing
    assert bot.gear.smith_misses == 1 and bot.gear.smith_failed_at
    assert any("died on the way to him" in line for line in bot.lines)
    assert not smith.trip(as_bot(bot)) and len(ways) == 1            # not the same way at once
    for _n in range(smith.MISSES - 1):
        bot.clock.sleep(smith.RETRY)
        with pytest.raises(Respawned):
            smith.trip(as_bot(bot))
    bot.clock.sleep(smith.RETRY)
    assert not smith.trip(as_bot(bot)) and len(ways) == smith.MISSES  # given up: no death for ever
    assert not bot.gear.smith_wanted and not bot.gear.stuck


def test_a_death_on_the_way_with_a_broken_piece_stops_as_any_failed_try(monkeypatch: pytest.MonkeyPatch) -> None:
    dying(monkeypatch)
    bot = wanting(Smithy({1: ("Sword", -1)}))
    with pytest.raises(Respawned):
        smith.trip(as_bot(bot))
    assert bot.gear.stuck and bot.gear.smith_stuck and not bot.gear.no_end_trip
    with pytest.raises(Stopped) as raised:
        repair.stop_if_stuck(as_bot(bot))
    assert raised.value.gear_broken and bot.finished


def test_after_a_death_on_the_way_at_the_end_no_second_way(monkeypatch: pytest.MonkeyPatch) -> None:
    ways = dying(monkeypatch)
    bot = wanting(Smithy({1: ("Ring", 1)}), {1: "low"})
    bot.finishing = True
    with pytest.raises(Respawned):
        smith.at_end(as_bot(bot))
    bot.clock.sleep(smith.RETRY * 2)
    assert not smith.at_end(as_bot(bot)) and len(ways) == 1
    assert bot.gear.no_end_trip and not bot.gear.smith_wanted


def test_the_death_that_ends_the_run_on_the_way_brings_no_trip_at_its_end(monkeypatch: pytest.MonkeyPatch) -> None:
    ways: list[int] = []
    bot = wanting(Smithy({1: ("Ring", 1)}), {1: "low"})

    def visit(*_a: Any, **_k: Any) -> str:
        ways.append(1)
        bot.deaths += 1
        raise Stopped("died 3 times - stopping; this place may be too hard", final=True)
    monkeypatch.setattr(town, "visit", visit)
    with pytest.raises(Stopped):
        smith.trip(as_bot(bot))
    bot.finishing = True                                         # the end of the run, after that death
    bot.clock.sleep(smith.RETRY * 2)
    assert not smith.at_end(as_bot(bot)) and len(ways) == 1
    bot.finishing = False                                        # ... and the trips of its After farming list
    assert not smith.trip(as_bot(bot)) and len(ways) == 1


@pytest.mark.parametrize("setback", [Respawned, LosingFight])
@pytest.mark.parametrize("direct", [False, True])
def test_a_setback_on_the_way_to_safety_does_not_lose_the_gear_stop(direct: bool,
                                                                    setback: type[Exception]) -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}), repair_with="toolbox")

    def die() -> None:
        raise setback()
    bot.finish = die  # type: ignore[method-assign]
    bot.gear.stuck = not direct
    with pytest.raises(Stopped) as raised:
        if direct:
            repair.repair(as_bot(bot), ["Sword"])                # no toolbox at all
        else:
            repair.stop_if_stuck(as_bot(bot))                    # the stop that waited for the fight's end
    assert raised.value.gear_broken and not bot.repairing


# ------------------------------------------------------------------ the price on his list
@pytest.mark.parametrize("cost", ["cost 5000 Arnebia", "cost 1001 Arnebia", "cost 5 diamonds",
                                  "cost 1000 Arnebia or 5 diamonds", ""])
def test_a_piece_is_confirmed_only_for_the_fee_or_less_in_arnebia(cost: str) -> None:
    shop = Smithy({1: ("Ring", 1)})
    shop.cost = cost
    bot = wanting(shop, {1: "low"})
    assert smith.trip(as_bot(bot))
    assert (1, 1) not in shop.chosen and (-1,) not in shop.chosen and shop.money == 50000
    assert bot.gear.spent == 0 and bot.gear.smith_given_up == {1: "low"}
    assert any("doesn't ask 1000 arnebia or less" in line for line in bot.lines)


def test_a_piece_called_diamond_is_repaired_and_a_lower_price_is_what_is_counted() -> None:
    shop = Smithy({1: ("lzs0lzs2243lzs1lzsdiamond wedding ring", 1)}, money=900)
    shop.cost = "cost 800 Arnebia"
    bot = wanting(shop, {1: "low"})
    assert smith.trip(as_bot(bot)) is False and bot.visits == 0   # under the fee: he isn't walked to
    shop.money = 5000
    bot.clock.sleep(smith.RETRY)
    assert smith.trip(as_bot(bot))
    assert shop.money == 4200 and bot.gear.spent == 800
    assert any("(800 arnebia)" in line for line in bot.lines)


# ------------------------------------------------------------------ one failure doesn't decide the rest
def test_with_the_stop_unticked_a_piece_he_cannot_mend_keeps_him_from_no_other() -> None:
    shop = Smithy({1: ("Medal", -1), 2: ("Cape", 1)})
    shop.listed = {2}
    bot = wanting(shop, stop_when_gear_broken=False)
    assert smith.trip(as_bot(bot)) and not bot.finished
    assert not smith.ask(as_bot(bot))                             # nothing else to mend: no trip for that one
    bot.gear.warned = {2: "low"}
    assert smith.ask(as_bot(bot)) and smith.trip(as_bot(bot)) and shop.money == 49000


def test_old_misses_don_t_count_against_a_later_time() -> None:
    shop = Smithy({1: ("Ring", 1)}, money=0)
    bot = wanting(shop, {1: "low"})
    for _n in range(smith.MISSES - 1):
        smith.trip(as_bot(bot))
        bot.clock.sleep(smith.RETRY)
    smith.mended(as_bot(bot))                                     # a toolbox did it
    assert bot.gear.smith_misses == 0 and bot.gear.smith_failed_at == 0.0
    bot.gear.warned = {1: "low"}
    assert smith.ask(as_bot(bot))
    smith.trip(as_bot(bot))
    assert bot.gear.smith_wanted and not bot.gear.smith_given_up  # its first miss, tried again


def test_toolboxes_that_came_before_the_repair_failed_don_t_cancel_the_trip() -> None:
    shop = Smithy({1: ("Sword", 1)})
    bot = wanting(shop, {1: "low"})                               # no toolbox yet
    shop.worn[1]["equipped"] = -1                                 # two came, one was used and it stays broken
    bot.tools = [("Alloy Toolbox", None, 1)]
    repair._cannot_repair(as_bot(bot))  # pyright: ignore[reportPrivateUsage]
    assert smith.trip(as_bot(bot)) and shop.worn[1]["equipped"] == 1


def test_a_way_that_fails_is_tried_again_later(monkeypatch: pytest.MonkeyPatch) -> None:
    def visit(*_a: Any, **_k: Any) -> str:
        raise Stopped("couldn't talk to Smith Ann")
    monkeypatch.setattr(town, "visit", visit)
    bot = wanting(Smithy({1: ("Ring", 1)}), {1: "low"})
    assert smith.trip(as_bot(bot)) and bot.gear.smith_wanted and not bot.gear.smith_given_up
    tried: list[str] = []

    def again(*_a: Any, **_k: Any) -> str:
        tried.append("there")
        raise Stopped("couldn't talk to Smith Ann")
    monkeypatch.setattr(town, "visit", again)
    bot.clock.sleep(smith.RETRY - 1)
    assert not smith.trip(as_bot(bot)) and not tried             # no second way there before the wait
    bot.clock.sleep(1)
    assert smith.trip(as_bot(bot)) and tried == ["there"]


def test_no_gear_stop_on_the_last_way_of_the_run() -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}))
    bot.finishing, bot.gear.stuck = True, True
    repair.stop_if_stuck(as_bot(bot))
    assert smith.ask(as_bot(bot)) and not bot.finished
    assert bot.gear.smith_wanted                                  # the end's own trip takes it (at_end)
    assert not any("as soon as we can" in line for line in bot.lines)


@pytest.mark.parametrize("saved,now", [("toolbox", "toolbox_smith"), ("off", "off"), (None, "toolbox_smith")])
def test_a_saved_profile_moves_to_the_new_choice_once(saved: str | None, now: str) -> None:
    p: dict[str, Any] = {} if saved is None else {"repair_with": saved}
    step = next(s for s in settings.UPGRADES if _marks(s))
    step(p)
    p.setdefault("repair_with", settings.PROFILE_DEFAULTS["repair_with"])
    assert p["repair_with"] == now and p["repair_smith"]
    p["repair_with"] = "toolbox"                 # chosen afterwards: it stays
    step(p)
    assert p["repair_with"] == "toolbox"


def _marks(step: Any) -> bool:
    probe: dict[str, Any] = {"repair_with": "toolbox"}
    try:
        step(probe)
    except Exception:
        return False
    return bool(probe.get("repair_smith"))


def test_a_warning_that_comes_on_the_way_is_mended_in_the_same_visit(monkeypatch: pytest.MonkeyPatch) -> None:
    shop = Smithy({1: ("Ring", 1), 2: ("Cape", 1)})
    arrive = town.visit

    def visit(b: Any, role: str, candidates: Any = None, back_to: Any = None) -> str | None:
        shop.wear = [{"uid": 2, "t": 1_000_000, "broken": False}]
        return arrive(b, role, candidates=candidates, back_to=back_to)
    monkeypatch.setattr(town, "visit", visit)
    bot = wanting(shop, {1: "low"})
    assert smith.trip(as_bot(bot)) and bot.visits == 1
    assert [c for c in shop.chosen if len(c) == 2] == [(1, 1), (1, 2)] and not bot.gear.warned


def test_a_piece_that_is_not_worn_any_more_is_left_alone() -> None:
    shop = Smithy({1: ("Ring", 1)})
    bot = wanting(shop, {1: "low", 9: "low"})               # 9: taken off since it was warned
    assert smith.trip(as_bot(bot)) and [c for c in shop.chosen if len(c) == 2] == [(1, 1)]


def test_a_bag_that_cannot_be_read_does_not_hold_the_trip_back(monkeypatch: pytest.MonkeyPatch) -> None:
    def unread(b: Any) -> int:
        raise RuntimeError("the bag isn't read yet")
    monkeypatch.setattr(transfer, "arnebia", unread)
    shop = Smithy({1: ("Ring", 1)})
    bot = wanting(shop, {1: "low"})
    assert smith.trip(as_bot(bot)) and bot.gear.spent == 1000


@pytest.mark.parametrize("module,name", [("hazards", "leaving"), ("restarts", "put_off")])
def test_a_danger_zone_or_a_restart_puts_the_trip_off(monkeypatch: pytest.MonkeyPatch, module: str,
                                                      name: str) -> None:
    bot = wanting(Smithy({1: ("Sword", -1)}))

    def yes(*_a: Any, **_k: Any) -> bool:
        return True
    with monkeypatch.context() as m:
        m.setattr(getattr(smith, module), name, yes)
        assert not smith.trip(as_bot(bot)) and bot.visits == 0 and bot.gear.smith_wanted
    assert smith.trip(as_bot(bot))


def test_a_run_carried_on_finds_the_broken_piece_and_goes() -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}))                  # nothing kept from before the cut
    assert repair.check(as_bot(bot)) is False
    assert bot.gear.smith_wanted and not bot.finished
    assert smith.trip(as_bot(bot)) and bot.shop.worn[1]["equipped"] == 1


def test_an_agent_without_warnings_still_sends_a_broken_piece_to_him() -> None:
    shop = Smithy({1: ("Sword", -1), 2: ("Cape", 1)})
    shop.old_agent = True
    bot = Bot(shop)
    repair.check(as_bot(bot))
    assert smith.trip(as_bot(bot)) and [c for c in shop.chosen if len(c) == 2] == [(1, 1)]


def test_a_menu_that_cannot_be_chosen_in_is_said_and_tried_again_later(monkeypatch: pytest.MonkeyPatch) -> None:
    def cannot(b: Any, top: dict[str, Any], row: int, col: int) -> bool:
        return False
    monkeypatch.setattr(menus, "choose_at", cannot)
    bot = wanting(Smithy({1: ("Ring", 1)}), {1: "low"})
    assert smith.trip(as_bot(bot))
    assert any("couldn't choose" in line for line in bot.lines)
    assert bot.gear.smith_wanted and not bot.gear.smith_given_up


@pytest.mark.parametrize("how", ["stopped", "day over"])
def test_stop_and_the_day_s_stop_on_the_way_are_passed_on(monkeypatch: pytest.MonkeyPatch, how: str) -> None:
    bot = wanting(Smithy({1: ("Ring", 1)}), {1: "low"})
    stop = DayOver("the day is over") if how == "day over" else Stopped("stopped by you")

    def visit(*_a: Any, **_k: Any) -> str:
        if how == "stopped":
            bot.stop_event.set()
        raise stop
    monkeypatch.setattr(town, "visit", visit)
    with pytest.raises(Stopped) as raised:
        smith.trip(as_bot(bot))
    assert raised.value is stop and not bot.repairing and not bot.gear.smith_failed_at


@pytest.mark.parametrize("mid", [206, 4401, 4201])         # a secret room, a wedding hall, a gang's area
def test_from_a_place_the_game_leads_out_of_the_trip_waits(mid: int) -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}))
    bot.here = mid
    assert smith.ask(as_bot(bot)) and not smith.trip(as_bot(bot)) and bot.gear.smith_wanted
    bot.here = FIELD
    assert smith.trip(as_bot(bot))


def test_a_confirmation_that_never_comes_is_asked_three_times() -> None:
    shop = Smithy({1: ("Ring", 1)})
    answer = shop.choose

    def no_question(cmd: tuple[int, ...]) -> None:
        if len(cmd) == 2:
            shop.chosen.append(cmd)                        # picked, and nothing comes
            return
        answer(cmd)
    shop.choose = no_question  # type: ignore[method-assign]
    bot = wanting(shop, {1: "low"})
    assert smith.trip(as_bot(bot))
    assert shop.chosen.count((1, 1)) == smith.ASKS and (-1,) not in shop.chosen
    assert any("didn't ask to confirm" in line for line in bot.lines)
    assert bot.gear.smith_wanted and not bot.gear.smith_given_up          # tried again later


def test_nothing_repairable_with_a_broken_piece_is_a_failure() -> None:
    shop = Smithy({1: ("Sword", -1)})
    shop.listed = set()                                    # "No repairable equipment" at the first choice
    bot = wanting(shop)
    with pytest.raises(Stopped) as raised:
        smith.trip(as_bot(bot))
    assert raised.value.gear_broken and bot.gear.smith_given_up == {1: "broken"}


def test_a_piece_brings_one_trip_at_its_warning_and_one_when_it_breaks_no_more() -> None:
    shop = Smithy({1: ("Ring", 1)})
    shop.mends = False                                     # still listed after every Confirm
    bot = wanting(shop, {1: "low"}, stop_when_gear_broken=False)
    assert smith.trip(as_bot(bot))
    assert not smith.ask(as_bot(bot)) and not smith.trip(as_bot(bot))      # the same warning: no second trip
    shop.worn[1]["equipped"] = -1
    assert smith.ask(as_bot(bot)) and smith.trip(as_bot(bot))
    assert not smith.ask(as_bot(bot)) and not smith.trip(as_bot(bot)) and bot.visits == 2


def test_the_gear_state_starts_empty_for_each_run() -> None:
    g = repair.Gear()
    assert (g.smith_wanted, g.smith_given_up, g.smith_misses, g.weak_mended, g.spent) == (False, {}, 0, set(), 0)
    assert (g.unmended, g.no_end_trip, g.box_failed) == (set(), False, set())


def test_a_file_written_by_hand_that_says_toolbox_stays_toolboxes_only() -> None:
    step = next(s for s in settings.UPGRADES if _marks(s))
    p: dict[str, Any] = {"repair_with": "toolbox", **dict.fromkeys(settings.ONE_TIME_MARKS, True)}
    step(p)                                                # (as an import of such a file marks it)
    assert p["repair_with"] == "toolbox"


# ------------------------------------------------------------------ the places the trip is made from
class Farmer(FarmingMixin):
    def __init__(self) -> None:
        self.went: list[Any] = []
        self.in_instance = False

    def me(self) -> dict[str, Any]:
        return {"x": 40.0, "y": 50.0}

    def travel(self, dst: int | str, cell: tuple[float, float] | None = None) -> None:
        self.went.append((dst, cell))

    def set_modes(self) -> None:
        self.went.append("modes")

    def log(self, line: str, speak: bool = False) -> None:
        pass

    def timed(self, phase: str) -> Any:
        return nullcontext()

    def bag_check(self) -> bool:
        raise AssertionError("the blacksmith comes first")


def test_between_fights_the_farm_goes_to_him_and_back_to_its_spot(monkeypatch: pytest.MonkeyPatch) -> None:
    def yes(b: Any) -> bool:
        return True

    def no(b: Any) -> bool:
        return False
    monkeypatch.setattr(smith, "now", yes)
    monkeypatch.setattr(smith, "trip", yes)
    farmer = Farmer()
    assert farmer._between_fights(FIELD)  # pyright: ignore[reportPrivateUsage]
    assert farmer.went == [(FIELD, (40.0, 50.0)), "modes"]
    monkeypatch.setattr(smith, "trip", no)                # no money, a toolbox turned up: no going back
    farmer.went.clear()
    assert not farmer.smith_trip(FIELD) and farmer.went == []


def test_a_repair_on_a_trip_s_way_is_planned_from_where_it_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    class Road:
        def __init__(self) -> None:
            self.where, self.p = FIELD, dict[str, Any]()
            self.planned: list[int] = []
            self.walk_left = self.walk_target = None

        def map_id(self) -> int:
            return self.where

        def restock_on_the_way(self) -> None:
            pass

        _next_legs = travel_part.TravelMixin._next_legs  # pyright: ignore[reportPrivateUsage]

        def _plan_legs(self, mid: int, dst: int, cell: Any, avoid: set[Any]) -> list[dict[str, Any]]:
            self.planned.append(mid)
            self.where = dst
            return []

    road = Road()
    detours = [1041]

    def detour(b: Any) -> bool:
        if not detours:
            return False
        road.where = detours.pop()                        # the blacksmith's city
        return True

    def no_ride(mid: int) -> bool:
        return False
    monkeypatch.setattr(travel_part.smith, "trip", detour)
    monkeypatch.setattr(travel_part.atlas, "is_ride", no_ride)
    travel_part.TravelMixin._travel(as_bot(road), 5121, None, set())  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert road.planned == [1041]


@pytest.mark.parametrize("fails", [False, True])
def test_the_end_of_the_run_is_marked_as_finishing_and_put_back(fails: bool) -> None:
    class Ending(FarmingMixin):
        def __init__(self) -> None:
            self.seen: list[bool] = []
            self.finishing = False

        def _finish_run(self) -> None:
            self.seen.append(self.finishing)
            if len(self.seen) == 1:
                self.finish()                            # (a stop on the way back can finish again)
            elif fails:
                raise Stopped("the way failed")
            self.seen.append(self.finishing)

    ending = Ending()
    if fails:
        with pytest.raises(Stopped):
            ending.finish()
    else:
        ending.finish()
    assert all(ending.seen) and not ending.finishing


# ------------------------------------------------------------- walking runs, and the end of a run
def test_a_survey_or_the_walk_home_goes_to_him() -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}))
    bot.walk_only = True                                  # a survey: no fights, but no player either
    assert repair.check(as_bot(bot)) is False and bot.gear.smith_wanted
    assert smith.trip(as_bot(bot)) and bot.shop.worn[1]["equipped"] == 1


def test_no_trip_from_inside_the_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    inner: list[bool] = []
    arrive = town.visit

    def visit(b: Any, role: str, candidates: Any = None, back_to: Any = None) -> str | None:
        inner.append(smith.trip(as_bot(b)))              # as travel does on the way there
        return arrive(b, role, candidates=candidates, back_to=back_to)
    monkeypatch.setattr(town, "visit", visit)
    bot = wanting(Smithy({1: ("Ring", 1)}), {1: "low"})
    assert smith.trip(as_bot(bot)) and inner == [False] and bot.visits == 1


def test_the_end_of_the_run_takes_what_is_warned_to_him() -> None:
    bot = Bot(Smithy({1: ("Ring", 1)}))
    bot.finishing, bot.gear.warned = True, {1: "low"}
    assert smith.ask(as_bot(bot)) and not smith.trip(as_bot(bot)) and bot.visits == 0
    assert smith.at_end(as_bot(bot)) and bot.visits == 1 and not bot.gear.warned


@pytest.mark.parametrize("why", ["stop", "marked", "repairing", "walking"])
def test_no_trip_at_the_end(why: str) -> None:
    bot = wanting(Smithy({1: ("Sword", -1)}))
    bot.finishing = True
    if why == "stop":
        bot.stop_event.set()
    elif why == "marked":
        smith.not_at_the_end(as_bot(bot))
    else:
        setattr(bot, "repairing" if why == "repairing" else "player_here", True)
    assert not smith.at_end(as_bot(bot)) and bot.visits == 0


def test_no_trip_at_the_end_of_a_run_stopped_for_the_gear() -> None:
    bot = wanting(Smithy({1: ("Sword", -1), 2: ("Cape", 1)}))
    bot.gear.warned, bot.gear.stuck = {2: "low"}, True
    with pytest.raises(Stopped):
        repair.stop_if_stuck(as_bot(bot))
    assert bot.finished and not smith.at_end(as_bot(bot)) and bot.visits == 0


def test_no_trip_at_the_end_after_the_stop_without_a_toolbox() -> None:
    bot = wanting(Smithy({1: ("Sword", -1), 2: ("Cape", 1)}))
    bot.gear.warned, bot.gear.smith_given_up = {2: "low"}, {1: "broken"}
    with pytest.raises(Stopped):
        repair.repair(as_bot(bot), ["Sword"])
    assert bot.finished and not smith.at_end(as_bot(bot)) and bot.visits == 0


class Ender(Bot):
    """The end of a run (FarmingMixin._finish_at), from a spot of a farming map."""

    def __init__(self, shop: Smithy, end: tuple[Any, ...]) -> None:
        super().__init__(shop)
        self.end_place = end
        self.went: list[Any] = []
        self.finishing = True

    def me(self) -> dict[str, Any]:
        return {"x": 40.0, "y": 50.0}

    def travel(self, dst: int, cell: Any = None) -> None:
        self.went.append((dst, cell))
        self.here = dst

    def _out_of_the_dungeon_first(self) -> None:
        pass

    def _mend_before_the_end(self, stay: bool) -> None:
        FarmingMixin._mend_before_the_end(as_bot(self), stay)  # pyright: ignore[reportPrivateUsage, reportArgumentType]

    def _finish_safe(self) -> None:
        self.went.append("safe")

    def _finish_off(self) -> None:
        self.went.append("off")


@pytest.mark.parametrize("end,then", [(("here",), [(FIELD, (40.0, 50.0)), "off"]), (("safe",), ["safe"])])
def test_the_way_to_the_end_place_starts_at_the_blacksmith(monkeypatch: pytest.MonkeyPatch, end: tuple[Any, ...],
                                                          then: list[Any]) -> None:
    arrive = town.visit

    def visit(b: Any, role: str, candidates: Any = None, back_to: Any = None) -> str | None:
        b.here = 1041                                     # his city
        return arrive(b, role, candidates=candidates, back_to=back_to)
    monkeypatch.setattr(town, "visit", visit)
    bot = Ender(Smithy({1: ("Ring", 1)}), end)
    bot.gear.warned = {1: "low"}
    assert smith.ask(as_bot(bot))
    FarmingMixin._finish_at(as_bot(bot))  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert bot.visits == 1 and not bot.gear.warned and bot.went == then


def test_an_end_with_nothing_for_him_goes_straight_there() -> None:
    bot = Ender(Smithy({1: ("Ring", 1)}), ("here",))
    FarmingMixin._finish_at(as_bot(bot))  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert bot.visits == 0 and bot.went == ["off"]


def test_a_walking_assistant_is_not_stopped_any_sooner() -> None:
    bot = Bot(Smithy({1: ("Ring", 1)}))
    bot.player_here = True  # pyright: ignore[reportAttributeAccessIssue]
    bot.gear.warned, bot.gear.failed_at = {1: "low"}, bot.clock.time()
    bot.shop.worn[1]["equipped"] = -1
    assert not smith.look(as_bot(bot)) and bot.gear.failed_at == bot.clock.time()


# ------------------------------------------------- a toolbox under the character's level
QUESTION_60 = "Do you want to repair all the equipment that is already equipped?Restrict repairable equipment level: 60 "


class Boxed(Bot):
    """A level-69 character with Small Toolboxes (up to level 60): the game uses one up and mends."""

    def __init__(self, shop: Smithy, boxes: int = 3) -> None:
        super().__init__(shop)
        self.last_me = {"sheet": {"level": 69}}
        self.boxes, self.used, self.mends_broken = boxes, 0, True

    def _json(self, line: str) -> Any:
        return self.bag_rows() if line == "mem bag" else super()._json(line)

    def bag_rows(self) -> list[dict[str, Any]]:
        return [{"name": "Small Toolbox", "count": self.boxes}]

    def use_item(self, name: str) -> bool:
        return True

    def wait_dialog(self, t: float) -> dict[str, Any] | None:
        return {"open": True, "top": {"rows": [[{"text": QUESTION_60}]]}}

    def note_dialog(self, d: dict[str, Any], why: str) -> None:
        pass

    def choose(self, pattern: str) -> dict[str, Any] | None:
        self.boxes -= 1
        self.used += 1
        for row in self.shop.worn.values():
            if self.mends_broken:
                row["equipped"] = 1
        return {"text": "Confirm"}

    def look_after(self, warned: int | None = None, broke: int | None = None) -> None:
        """A check a minute later, with a new warning or a piece broken."""
        self.clock.sleep(60.0)
        if warned:
            self.shop.wear = [{"uid": warned, "t": int(self.clock.time() * 1000), "broken": False}]
        if broke:
            self.shop.worn[broke]["equipped"] = -1
        repair.check(as_bot(self))


def test_a_piece_that_warns_again_soon_after_a_weak_toolbox_goes_to_him() -> None:
    bot = Boxed(Smithy({1: ("Ring", 1)}))
    bot.look_after(warned=1)
    assert bot.used == 1 and bot.gear.weak_mended == {1} and not bot.gear.smith_wanted
    bot.look_after(warned=1)
    assert bot.used == 1 and bot.gear.smith_wanted and bot.gear.unmended == {1}


def test_a_warning_long_after_a_weak_toolbox_is_ordinary_wear() -> None:
    bot = Boxed(Smithy({1: ("Ring", 1)}))
    bot.look_after(warned=1)
    bot.clock.sleep(4 * 3600.0)
    bot.look_after(warned=1)
    assert bot.used == 2 and not bot.gear.smith_wanted and not bot.gear.unmended


def test_a_piece_set_aside_from_the_toolboxes_goes_to_him_and_is_forgotten_once_mended() -> None:
    bot = Boxed(Smithy({1: ("Ring", 1), 2: ("Cape", 1)}), boxes=10)
    bot.last_me = {"sheet": {"level": 50}}                  # the Small Toolbox covers it all
    for _again in range(5):                                 # it warns again two minutes after each repair
        bot.clock.sleep(repair.AFTER_REPAIR)
        bot.look_after(warned=1)
    assert bot.used == 3 and bot.gear.smith_wanted and list(bot.gear.set_aside) == [1]
    assert any("it goes to the blacksmith" in line for line in bot.lines)
    assert not any("no toolbox can repair" in line for line in bot.lines)
    assert smith.trip(as_bot(bot)) is True
    assert [c for c in bot.shop.chosen if len(c) == 2] == [(1, 1)]
    assert not bot.gear.set_aside and not bot.gear.again and not bot.gear.warned
    bot.clock.sleep(repair.AFTER_REPAIR)
    bot.look_after(warned=1)
    assert bot.used == 4 and not bot.gear.smith_wanted      # repaired by toolbox again
    assert bot.gear.again == {1: 1}                         # ... and his repair is the one it came back after


def test_a_piece_set_aside_that_he_cannot_mend_takes_no_toolbox() -> None:
    bot = Boxed(Smithy({1: ("Ring", 1)}), boxes=10)
    bot.last_me = {"sheet": {"level": 50}}
    bot.shop.mends = False                                  # it stays on his list
    for _again in range(4):
        bot.clock.sleep(repair.AFTER_REPAIR)
        bot.look_after(warned=1)
    assert bot.used == 3
    assert smith.trip(as_bot(bot)) is True                  # he fails, and it is said
    assert any("couldn't repair Ring" in line for line in bot.lines)
    for _again in range(4):
        bot.clock.sleep(smith.RETRY)
        bot.look_after(warned=1)
        smith.trip(as_bot(bot))
    assert bot.used == 3 and not bot.finished               # never a toolbox, never a stop


def held_back_and_broken(money: int = 0) -> Boxed:
    """The toolbox mended it, it warned again, then broke: it waits for a blacksmith we can't pay."""
    bot = Boxed(Smithy({1: ("Ring", 1)}, money=money))
    bot.look_after(warned=1)
    bot.look_after(warned=1)
    bot.look_after(broke=1)
    assert bot.used == 1 and bot.gear.smith_wanted
    assert smith.trip(as_bot(bot)) is False
    return bot


def test_the_toolbox_held_back_is_tried_before_any_stop() -> None:
    bot = held_back_and_broken()
    assert not bot.finished and not bot.gear.stuck and not bot.gear.smith_wanted
    bot.look_after()
    assert bot.used == 2 and bot.shop.worn[1]["equipped"] == 1 and not bot.finished


def test_the_stop_comes_when_the_toolbox_held_back_cannot_either() -> None:
    bot = held_back_and_broken()
    bot.mends_broken = False
    with pytest.raises(Stopped) as raised:
        bot.look_after()
    assert bot.used == 2 and raised.value.gear_broken and bot.visits == 0
    assert any("neither a toolbox nor the blacksmith" in line for line in bot.lines)


def test_broken_where_no_blacksmith_can_be_had_the_toolbox_is_used() -> None:
    bot = Boxed(Smithy({1: ("Ring", 1)}))
    bot.look_after(warned=1)
    bot.look_after(warned=1)
    bot.here = DUNGEON
    bot.look_after(broke=1)
    assert bot.used == 2 and bot.shop.worn[1]["equipped"] == 1 and not bot.finished


@pytest.mark.parametrize("boxes_come", [False, True])
def test_a_toolbox_that_left_it_broken_in_a_dungeon_is_not_spent_again(boxes_come: bool) -> None:
    bot = Boxed(Smithy({1: ("Ring", 1)}))
    bot.here, bot.mends_broken = DUNGEON, False
    bot.look_after(broke=1)
    assert bot.used == 1 and bot.gear.smith_wanted and not bot.gear.stuck
    if boxes_come:
        bot.boxes += 1                                    # one that turns up is still tried
    for _wait in range(3):
        bot.clock.sleep(600.0)
        bot.look_after()
    assert bot.used == (2 if boxes_come else 1) and not bot.finished
    bot.here = FIELD
    assert smith.trip(as_bot(bot)) and bot.shop.worn[1]["equipped"] == 1     # out of it: the blacksmith


def one_held_back() -> Boxed:
    """The Ring warned again after a toolbox, so it waits for the blacksmith. The Sword is still whole."""
    bot = Boxed(Smithy({1: ("Ring", 1), 2: ("Sword", 1)}))
    bot.look_after(warned=1)
    bot.look_after(warned=1)
    assert bot.used == 1 and bot.gear.unmended == {1}
    return bot


def another_breaks_and_he_fails(why: str) -> Boxed:
    """... then the Sword breaks, and the trip made for both does not mend it."""
    bot = one_held_back()
    if why == "no money":
        bot.shop.money = 0
    elif why == "no menu":
        bot.shop.opens = False
    else:
        bot.shop.listed = {1}
    bot.look_after(broke=2)
    assert bot.used == 1 and bot.gear.smith_wanted                  # the blacksmith first: both at once
    smith.trip(as_bot(bot))
    return bot


@pytest.mark.parametrize("why", ["no money", "no menu", "not on his list"])
def test_another_piece_that_breaks_gets_a_toolbox_before_any_stop(why: str) -> None:
    bot = another_breaks_and_he_fails(why)
    assert not bot.finished and not bot.gear.stuck and bot.shop.worn[2]["equipped"] == -1
    bot.look_after()
    assert bot.used == 2 and bot.shop.worn[2]["equipped"] == 1 and not bot.finished


def test_the_stop_comes_when_that_toolbox_leaves_it_broken_too() -> None:
    bot = another_breaks_and_he_fails("no money")
    bot.mends_broken = False
    with pytest.raises(Stopped) as raised:
        bot.look_after()
    assert bot.used == 2 and raised.value.gear_broken


@pytest.mark.parametrize("mends", [True, False])
def test_another_piece_that_breaks_in_a_dungeon_gets_one_toolbox_at_once(mends: bool) -> None:
    bot = one_held_back()
    bot.here, bot.mends_broken = DUNGEON, mends
    bot.look_after(broke=2)
    assert bot.used == 2 and bot.shop.worn[2]["equipped"] == (1 if mends else -1)
    for _wait in range(3):
        bot.clock.sleep(600.0)
        bot.look_after()
    assert bot.used == 2 and not bot.finished


def test_a_piece_he_mended_counts_as_not_tried_when_it_breaks_again() -> None:
    bot = one_held_back()
    bot.here, bot.mends_broken = DUNGEON, False
    bot.look_after(broke=2)                                  # its toolbox leaves the Sword broken
    bot.here, bot.shop.money, bot.mends_broken = FIELD, smith.FEE, True
    assert smith.trip(as_bot(bot)) and bot.shop.worn[2]["equipped"] == 1      # the Ring waits for money
    bot.clock.sleep(smith.RETRY)
    bot.look_after(broke=2)
    smith.trip(as_bot(bot))
    assert not bot.finished
    bot.look_after()
    assert bot.shop.worn[2]["equipped"] == 1 and not bot.finished


def test_a_piece_mended_by_hand_counts_as_not_tried_when_it_breaks_again() -> None:
    bot = one_held_back()
    bot.here, bot.mends_broken = DUNGEON, False
    bot.look_after(broke=2)                                  # its toolbox leaves the Sword broken
    assert bot.gear.box_failed == {2}
    bot.look_after()
    assert bot.gear.box_failed == {2}                        # still broken: still tried
    bot.shop.worn[2]["equipped"] = 1
    bot.look_after()
    assert not bot.gear.box_failed


def test_with_the_stop_unticked_he_is_asked_again_for_what_the_toolbox_left_broken() -> None:
    bot = one_held_back()
    bot.p["stop_when_gear_broken"] = False
    bot.shop.money, bot.mends_broken = 0, False
    bot.look_after(broke=2)
    smith.trip(as_bot(bot))                       # no money for him: the toolbox, which leaves it broken
    bot.look_after()
    assert bot.used == 2 and bot.shop.worn[2]["equipped"] == -1 and not bot.finished
    bot.shop.money = 50000
    bot.clock.sleep(smith.RETRY)
    assert smith.trip(as_bot(bot)) and bot.shop.worn[2]["equipped"] == 1


def test_a_toolbox_already_tried_on_it_does_not_put_the_stop_off() -> None:
    bot = held_back_and_broken()
    bot.gear.unmended, bot.gear.box_failed, bot.gear.smith_given_up = {1}, {1}, {}
    bot.gear.smith_wanted, bot.gear.smith_failed_at = True, 0.0
    with pytest.raises(Stopped):
        smith.trip(as_bot(bot))


# ------------------------------------------------------------------------------- what is said
def test_no_toolbox_at_all_is_said_once() -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}))
    repair.repair(as_bot(bot), ["Sword"])
    repair.repair(as_bot(bot), ["Sword"])
    assert bot.lines == ["no toolbox can repair the gear - to the blacksmith as soon as we can"]


def test_a_warned_piece_not_on_his_list_is_said() -> None:
    shop = Smithy({1: ("Ring", 1), 2: ("Cape", 1)})
    shop.listed = {2}
    bot = wanting(shop, {1: "low"})
    smith.trip(as_bot(bot))
    assert any("couldn't repair Ring: it isn't on the blacksmith's list" in line for line in bot.lines)


# ------------------------------------------------------------------------------- following a player
def following(pieces: dict[int, tuple[str, int]], **p: Any) -> Bot:
    bot = Bot(Smithy(pieces), **p)
    bot.following = "Ann"
    return bot


def test_following_he_is_gone_to_only_instead_of_the_stop() -> None:
    assert smith.usable(as_bot(following({1: ("Sword", -1)})))
    assert not smith.usable(as_bot(following({1: ("Sword", 1)})))                      # a warning only
    assert not smith.usable(as_bot(following({1: ("Sword", -1)}, stop_when_gear_broken=False)))
    assert not smith.usable(as_bot(following({1: ("Sword", -1)}, repair_with="toolbox")))


def test_following_the_trip_repairs_and_comes_back_to_where_we_were() -> None:
    bot = following({1: ("Sword", -1)})
    assert smith.ask(as_bot(bot))
    assert follow._to_the_blacksmith(as_bot(bot))  # pyright: ignore[reportPrivateUsage]
    assert bot.visits == 1 and bot.shop.worn[1]["equipped"] == 1 and not bot.finished
    assert bot.went == [(FIELD, (12.0, 34.0))]
    assert not follow._to_the_blacksmith(as_bot(bot))  # pyright: ignore[reportPrivateUsage]


# ------------------------------------------------------------------- the arnebia reserve ("Never spend ... below")
RESERVE = "the arnebia reserve would be used"
UNREAD = "your arnebia couldn't be read, so the reserve can't be kept"
KEPT = int(settings.PROFILE_DEFAULTS["gem_keep_arnebia"])


def test_under_the_reserve_there_is_no_trip_and_a_broken_piece_stops_saying_why() -> None:
    shop = Smithy({1: ("Sword", -1)}, money=20999)
    bot = wanting(shop, gem_keep_arnebia=KEPT)
    with pytest.raises(Stopped) as raised:
        smith.trip(as_bot(bot))
    assert raised.value.gear_broken and bot.finished and bot.visits == 0 and shop.money == 20999
    why = "%s (20999 arnebia in the bag, 20000 kept, 1000 each)" % RESERVE
    assert any("couldn't repair Sword: " + why in line for line in bot.lines)
    assert sum("Bag and supplies" in line for line in bot.lines) == 1          # where it is set, told once


@pytest.mark.parametrize("kept", [KEPT, "20000", "no number", None, True])
def test_the_reserve_is_left_to_the_arnebia_and_no_more(kept: object) -> None:
    """A value that can't be read is the default, as for the potions."""
    shop = Smithy({1: ("Ring", 1)}, money=20999)
    bot = wanting(shop, {1: "low"}, gem_keep_arnebia=kept)
    assert not smith.trip(as_bot(bot)) and bot.visits == 0 and not bot.finished
    assert any(RESERVE in line for line in bot.lines) and bot.gear.smith_wanted
    shop.money = 21000
    assert not smith.trip(as_bot(bot))                                         # not before the wait
    bot.clock.sleep(smith.RETRY)
    assert smith.trip(as_bot(bot)) and shop.money == 20000


def test_a_warned_piece_under_the_reserve_never_stops_and_is_left_after_three_looks() -> None:
    bot = wanting(Smithy({1: ("Ring", 1)}, money=100 + KEPT), {1: "low"}, gem_keep_arnebia=KEPT)
    for _look in range(smith.MISSES):
        assert not smith.trip(as_bot(bot))
        bot.clock.sleep(smith.RETRY)
    assert bot.visits == 0 and not bot.gear.smith_wanted and not bot.gear.stuck and not bot.finished


def test_under_the_reserve_with_the_stop_unticked_the_run_goes_on() -> None:
    bot = wanting(Smithy({1: ("Sword", -1)}, money=500 + KEPT), gem_keep_arnebia=KEPT, stop_when_gear_broken=False)
    assert not smith.trip(as_bot(bot)) and not bot.finished and bot.visits == 0 and bot.gear.smith_wanted


def test_under_the_reserve_a_toolbox_not_tried_yet_is_used_first() -> None:
    bot = wanting(Smithy({1: ("Sword", -1)}, money=KEPT), gem_keep_arnebia=KEPT)
    bot.gear.smith_had = 1                                    # it was there already, and not tried on the Sword
    bot.tools = [("Small Toolbox", None, 1)]
    assert not smith.trip(as_bot(bot)) and not bot.finished and not bot.gear.stuck


def test_the_reserve_mends_what_fits_above_it_then_stops_for_the_other_broken_piece() -> None:
    shop = Smithy({1: ("Sword", -1), 2: ("Cape", -1)}, money=KEPT + 1500)
    bot = wanting(shop, gem_keep_arnebia=KEPT)
    with pytest.raises(Stopped):
        smith.trip(as_bot(bot))
    assert shop.money == KEPT + 500 and bot.gear.spent == 1000 and shop.worn[1]["equipped"] == 1
    assert [c for c in shop.chosen if c == (-1,)] == [(-1,)] and shop.menu is None
    assert any("couldn't repair Cape: " + RESERVE in line for line in bot.lines)


def test_a_bag_that_lags_behind_a_repair_does_not_take_from_the_reserve(monkeypatch: pytest.MonkeyPatch) -> None:
    def as_before(b: Any) -> int:
        return KEPT + 1500                                                   # it still says so after the repair
    monkeypatch.setattr(transfer, "arnebia", as_before)
    shop = Smithy({1: ("Ring", 1), 2: ("Cape", 1)})
    bot = wanting(shop, {1: "low", 2: "low"}, gem_keep_arnebia=KEPT)
    assert smith.trip(as_bot(bot))
    assert bot.gear.spent == 1000 and [c for c in shop.chosen if c == (-1,)] == [(-1,)]


def unreadable(b: Any) -> int:
    raise RuntimeError("the bag isn't read yet")


def test_a_bag_that_cannot_be_read_spends_nothing_of_a_reserve_nor_stops_at_once(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transfer, "arnebia", unreadable)
    bot = wanting(Smithy({1: ("Sword", -1)}), gem_keep_arnebia=KEPT)
    for _look in range(smith.MISSES - 1):
        assert not smith.trip(as_bot(bot)) and not bot.finished and bot.gear.smith_wanted
        bot.clock.sleep(smith.RETRY)
    with pytest.raises(Stopped):                              # three times over: it isn't coming
        smith.trip(as_bot(bot))
    assert bot.visits == 0 and any(UNREAD in line for line in bot.lines)


def test_a_bag_that_goes_unread_at_the_blacksmith_confirms_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    reads: list[int] = []

    def once(b: Any) -> int:
        reads.append(1)
        return 50000 if len(reads) == 1 else unreadable(b)
    monkeypatch.setattr(transfer, "arnebia", once)
    shop = Smithy({1: ("Sword", -1)})
    bot = wanting(shop, gem_keep_arnebia=KEPT)
    assert smith.trip(as_bot(bot)) and not bot.finished
    assert (-1,) not in shop.chosen and shop.money == 50000 and shop.menu is None and bot.gear.smith_wanted


def test_under_the_reserve_at_the_end_of_the_run_it_says_why_and_stops_nothing() -> None:
    bot = wanting(Smithy({1: ("Sword", -1)}, money=KEPT), gem_keep_arnebia=KEPT)
    bot.finishing = True
    assert not smith.at_end(as_bot(bot)) and bot.visits == 0 and not bot.finished
    assert any(RESERVE in line for line in bot.lines)
