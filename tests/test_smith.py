"""Repairing at a city blacksmith when no toolbox can (engine/smith.py, and the decision in repair.py)."""

from __future__ import annotations

import threading
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import Clock, as_bot

from unclefarmer import settings, stats
from unclefarmer.engine import chores, menus, repair, smith, town, transfer
from unclefarmer.engine.bot import Stopped
from unclefarmer.engine.botparts import travel as travel_part
from unclefarmer.engine.botparts.base import DayOver, Respawned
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

    def top(self) -> dict[str, Any] | None:
        if self.menu == "npc":
            rows = [[{"cmd": [1]}], [{"cmd": [2]}], [{"cmd": [3]}]]
        elif self.menu == "list":
            rows = [[{"cmd": [1, uid]}] for uid in sorted(self.listed)]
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
                self.money -= smith.FEE
            self.menu = "list" if self.listed else None
            if not self.listed:
                self.said.append("No repairable equipment")


class Bot:
    def __init__(self, shop: Smithy, **p: Any) -> None:
        self.shop = shop
        self.p: dict[str, Any] = {**settings.PROFILE_DEFAULTS, **p}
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
        return [e["text"]] if "text" in e else []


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
    assert shop.money == 48000 and bot.gear.paid == 2000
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
        assert any("the blacksmith couldn't repair it" in line for line in bot.lines)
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
    assert shop.money == 500 and bot.gear.paid == 1000 and shop.worn[1]["equipped"] == 1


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
    assert bot.gear.warned == {1: "low"} and bot.gear.paid == 0 and not bot.gear.smith_wanted


@pytest.mark.parametrize("what", ["in_fight", "held", "repairing", "finishing", "walk_only", "coming"])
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


@pytest.mark.parametrize("what", ["player_here", "keyboard_tool", "check_only", "following", "dying_on_purpose"])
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


def test_a_death_on_the_way_keeps_the_want(monkeypatch: pytest.MonkeyPatch) -> None:
    def visit(*_a: Any, **_k: Any) -> str:
        raise Respawned()
    monkeypatch.setattr(town, "visit", visit)
    bot = wanting(Smithy({1: ("Ring", 1)}), {1: "low"})
    with pytest.raises(Respawned):
        smith.trip(as_bot(bot))
    assert bot.gear.smith_wanted and not bot.repairing and not bot.gear.smith_failed_at


def test_a_way_that_fails_is_tried_again_later(monkeypatch: pytest.MonkeyPatch) -> None:
    def visit(*_a: Any, **_k: Any) -> str:
        raise Stopped("couldn't talk to Smith Ann")
    monkeypatch.setattr(town, "visit", visit)
    bot = wanting(Smithy({1: ("Ring", 1)}), {1: "low"})
    assert smith.trip(as_bot(bot)) and bot.gear.smith_wanted and not bot.gear.smith_given_up


def test_no_gear_stop_on_the_last_way_of_the_run() -> None:
    bot = Bot(Smithy({1: ("Sword", -1)}))
    bot.finishing, bot.gear.stuck = True, True
    repair.stop_if_stuck(as_bot(bot))
    assert smith.ask(as_bot(bot)) and not bot.finished and not bot.gear.smith_wanted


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
    assert smith.trip(as_bot(bot)) and bot.gear.paid == 1000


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
    assert (g.smith_wanted, g.smith_given_up, g.smith_misses, g.weak_mended, g.paid) == (False, {}, 0, set(), 0)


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
