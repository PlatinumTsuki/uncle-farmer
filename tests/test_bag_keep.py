"""The bag manager's Keep choice must be saved, and every collection sale must leave what is in it.

Real code from end to end: the bag manager window, settings.save_profile / load_profile on a real
file, the real Bot reading the bag and the buyer's menu, town.sell_collection. Only the game is
pretended: its link (bag and dialog), the walk to the buyer, talking to him and the choice of a row in his menu.
"""

from __future__ import annotations

import threading
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from conftest import Clock, stand_in

from unclefarmer import settings
from unclefarmer.engine import gathering, town
from unclefarmer.engine.bot import Bot

wx = pytest.importorskip("wx")

FISH = ("Milkfish", "Grass carp")
WHO = "Hero"


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    window = wx.Frame(None)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


class Game:
    """The game's side: the bag, and the fish buyer's menu with one row per fish in the bag."""

    def __init__(self, bag: dict[str, int]) -> None:
        self.bag = dict(bag)
        self.open = 0

    def json(self, line: str) -> Any:
        if line == "mem bag":
            return [{"name": n, "count": c} for n, c in self.bag.items() if c > 0]
        if line == "dialog":
            if not self.open:
                return {"ok": True, "open": 0}
            rows = [[{"options": ["%d %s; Unit price 100 arnebia" % (c, n)]}]
                    for n, c in self.bag.items() if c > 0 and n in FISH]
            return {"ok": True, "open": 1, "top": {"row": 0, "col": 0, "rows": rows}}
        return {}

    def send(self, line: str) -> str:
        if line.startswith("key "):
            self.open = 0
            return "tapped"
        return "ok"


def sell_the_fish(monkeypatch: pytest.MonkeyPatch, clock: Clock, bag: dict[str, int], how: str = "tool",
                  refused: list[str] | None = None) -> Game:
    """A collection sale with the profile as the file holds it now."""
    game = Game(bag)
    bot = Bot(game, settings.load_profile(WHO), lambda _line, speak=False: None, threading.Event(), clock)

    def visit(b: Bot, role: str | None, name: str | None = None, candidates: Any = None,
              back_to: Any = None) -> str:
        game.open = 1
        return "Aquaculture Buyer"

    def pick(b: Bot, pattern: str, quantity: int | None = None) -> bool:
        if refused is not None:          # the game takes nothing: note what was asked
            refused.append(pattern)
            return False
        for item in game.bag:
            if "Unit price" in pattern and item.replace(" ", "\\ ") in pattern:
                game.bag[item] -= quantity or 0
                return True
        return False

    def talk(name: str, at: Any = None, stand: Any = None) -> bool:
        game.open = 1              # the menu opened again, after a sale took the last row
        return True

    monkeypatch.setattr(bot, "talk", talk)
    monkeypatch.setattr(town, "visit", stand_in(town.visit, visit))
    monkeypatch.setattr(town, "pick", stand_in(town.pick, pick))
    if how == "gathering":          # the sale at the end of a gathering run, as the run makes it
        gathering._sell(bot, {"sell": True, "store": False}, "Fishing")  # pyright: ignore[reportPrivateUsage]
    elif how == "clear bag":        # "Always sell gathering before going outside"
        town.sell_collection(bot, ("fish",), require_empty=True)
    else:                           # Tools / triggers / the script's sell_collection fish
        town.sell_collection(bot, ("fish",))
    return game


def open_window(frame: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from unclefarmer.gui import bagmanager
    d = bagmanager.BagManagerDialog(frame, WHO, settings.load_profile(WHO))
    def closed(_code: int) -> None: ...

    monkeypatch.setattr(d, "EndModal", closed)
    return d


def save(d: Any) -> None:
    d.on_ok(wx.CommandEvent())


def with_fish_in_the_scan() -> None:
    p = settings.load_profile(WHO)
    p["scan"] = {"bag": [{"name": n, "count": 4} for n in FISH]}
    settings.save_profile(WHO, p)


def sell_the_carp() -> None:
    """The player lists the other fish under Sell: an item with no choice is shown in Keep, and Keep is
    never sold to a collection buyer."""
    p = settings.load_profile(WHO)
    p["bag_rules"] = dict(p.get("bag_rules") or {}, **{"grass carp": {"action": "sell", "keep": 0}})
    settings.save_profile(WHO, p)


def move(d: Any, item: str, source: str, to: str) -> None:
    """Select the item in one of the Other items lists and move it, as the context menu does."""
    lists = d.item_lists
    lists.current = source
    lists.lists[source].SetSelection(lists.listed[source].index(item))
    lists.move(to)


def choose_keep(frame: Any, monkeypatch: pytest.MonkeyPatch, item: str) -> None:
    """The player puts the item in Keep (it is shown there already, so: out, and back)."""
    d = open_window(frame, monkeypatch)
    try:
        move(d, item, "keep", "store")
        move(d, item, "store", "keep")
        assert item in d.item_lists.members("keep")
        save(d)
    finally:
        d.Destroy()


# ---------------------------------------------------------------- the defect
def test_a_keep_choice_is_saved(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    with_fish_in_the_scan()
    choose_keep(frame, monkeypatch, "Milkfish")
    assert settings.load_profile(WHO)["bag_rules"] == {"milkfish": {"action": "keep", "keep": 0}}


@pytest.mark.parametrize("how", ["tool", "gathering", "clear bag"])
def test_a_collection_sale_leaves_what_the_player_put_in_keep(
        frame: Any, monkeypatch: pytest.MonkeyPatch, clock: Clock, how: str) -> None:
    from unclefarmer.engine import gathering as g
    def fishing(_bot: Any) -> tuple[str, int]:
        return "Fishing", 1

    monkeypatch.setattr(g, "read_skill", fishing)
    with_fish_in_the_scan()
    choose_keep(frame, monkeypatch, "Milkfish")
    sell_the_carp()
    game = sell_the_fish(monkeypatch, clock, {"Milkfish": 4, "Grass carp": 7}, how)
    assert game.bag == {"Milkfish": 4, "Grass carp": 0}      # the other fish, listed under Sell, is sold as before


def test_a_keep_rule_already_in_the_file_survives_a_save(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """From an import or a file written by hand: opening the window and saving must not drop it."""
    with_fish_in_the_scan()
    p = settings.load_profile(WHO)
    p["bag_rules"] = {"milkfish": {"action": "keep", "keep": 0}}
    settings.save_profile(WHO, p)
    d = open_window(frame, monkeypatch)
    try:
        save(d)
    finally:
        d.Destroy()
    assert settings.load_profile(WHO)["bag_rules"] == {"milkfish": {"action": "keep", "keep": 0}}


def test_an_item_added_by_name_stays_in_keep(frame: Any, monkeypatch: pytest.MonkeyPatch,
                                             clock: Clock) -> None:
    """Add an item puts it in the Keep list; after Save it is still there and a sale leaves it."""
    from unclefarmer.gui import bagmanager

    class Entry:
        def __init__(self, *_a: Any) -> None: ...

        def ShowModal(self) -> int:
            return wx.ID_OK

        def GetValue(self) -> str:
            return "Milkfish"

        def Destroy(self) -> None: ...

    monkeypatch.setattr(bagmanager.wx, "TextEntryDialog", Entry)
    d = open_window(frame, monkeypatch)          # an empty bag: the item isn't listed
    try:
        d.add_item()
        assert "Milkfish" in d.item_lists.members("keep")
        save(d)
    finally:
        d.Destroy()
    d = open_window(frame, monkeypatch)
    try:
        assert "milkfish" in [n.lower() for n in d.item_lists.members("keep")]
    finally:
        d.Destroy()
    sell_the_carp()
    game = sell_the_fish(monkeypatch, clock, {"Milkfish": 4, "Grass carp": 7})
    assert game.bag == {"Milkfish": 4, "Grass carp": 0}


def test_a_copied_keep_list_is_saved(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    theirs = {"bag_rules": {"milkfish": {"action": "keep", "keep": 0}},
              "scan": {"bag": [{"name": "Milkfish", "count": 2}]}}
    d = open_window(frame, monkeypatch)
    try:
        d.copy_parts(theirs, ["keep"], replace=False)
        save(d)
    finally:
        d.Destroy()
    assert settings.load_profile(WHO)["bag_rules"] == {"milkfish": {"action": "keep", "keep": 0}}


# ---------------------------------------------------------------- what must not change
def test_saving_without_choosing_still_protects_what_is_shown_in_keep(
        frame: Any, monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    """Items only shown in Keep because they were never sorted get no rule, yet a collection sale leaves them."""
    with_fish_in_the_scan()
    d = open_window(frame, monkeypatch)
    try:
        save(d)
    finally:
        d.Destroy()
    assert settings.load_profile(WHO)["bag_rules"] == {}
    game = sell_the_fish(monkeypatch, clock, {"Milkfish": 4, "Grass carp": 7})
    assert game.bag == {"Milkfish": 4, "Grass carp": 7}


def test_sell_and_the_number_left_still_work(frame: Any, monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    with_fish_in_the_scan()
    d = open_window(frame, monkeypatch)
    try:
        move(d, "Milkfish", "keep", "sell")
        d.item_lists.current = "sell"
        d.item_lists.show("sell")
        d.leave.SetValue(3)
        save(d)
    finally:
        d.Destroy()
    assert settings.load_profile(WHO)["bag_rules"] == {"milkfish": {"action": "sell", "keep": 3}}
    sell_the_carp()
    game = sell_the_fish(monkeypatch, clock, {"Milkfish": 4, "Grass carp": 7})
    assert game.bag == {"Milkfish": 3, "Grass carp": 0}


def test_an_older_profile_s_throw_list_is_read_as_it_was(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    p = settings.load_profile(WHO)
    p["bag_rules"] = {"old boots": {"action": "throw", "keep": 2}}
    settings.save_profile(WHO, p)
    d = open_window(frame, monkeypatch)
    try:
        save(d)
    finally:
        d.Destroy()
    assert settings.load_profile(WHO)["bag_rules"] == {"old boots": {"action": "throw", "keep": 2}}


# ---------------------------------------------------------------- the edge cases
def rules(who: str = WHO) -> dict[str, Any]:
    return settings.load_profile(who)["bag_rules"]


def put_rules(got: dict[str, Any], who: str = WHO) -> None:
    p = settings.load_profile(who)
    p["bag_rules"] = got
    settings.save_profile(who, p)


def add(d: Any, monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    from unclefarmer.gui import bagmanager

    class Entry:
        def __init__(self, *_a: Any) -> None: ...

        def ShowModal(self) -> int:
            return wx.ID_OK

        def GetValue(self) -> str:
            return text

        def Destroy(self) -> None: ...

    monkeypatch.setattr(bagmanager.wx, "TextEntryDialog", Entry)
    d.add_item()


def test_a_half_done_change_saves_nothing(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The window closed without Save (Cancel, or the program stopping): the file is as it was."""
    with_fish_in_the_scan()
    d = open_window(frame, monkeypatch)
    try:
        move(d, "Milkfish", "keep", "store")
        move(d, "Milkfish", "store", "keep")
    finally:
        d.Destroy()
    assert rules() == {}


def test_saving_twice_changes_nothing_more(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    with_fish_in_the_scan()
    put_rules({"milkfish": {"action": "keep", "keep": 0}})
    for _ in range(2):
        d = open_window(frame, monkeypatch)
        try:
            save(d)
        finally:
            d.Destroy()
    assert rules() == {"milkfish": {"action": "keep", "keep": 0}}


def test_a_keep_choice_for_an_item_no_longer_in_the_bag_stays(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Count 0, not in the last scan: still listed (in lower case, as saved) and still saved."""
    put_rules({"milkfish": {"action": "keep", "keep": 0}})
    d = open_window(frame, monkeypatch)
    try:
        assert "milkfish" in d.item_lists.members("keep")
        save(d)
    finally:
        d.Destroy()
    assert "milkfish" in rules()


def test_a_number_left_over_from_another_list_does_no_harm(frame: Any, monkeypatch: pytest.MonkeyPatch,
                                                           clock: Clock) -> None:
    """Store, leave 3, then back to Keep: all of it is kept, not only 3."""
    with_fish_in_the_scan()
    d = open_window(frame, monkeypatch)
    try:
        move(d, "Milkfish", "keep", "store")
        d.item_lists.current = "store"
        d.item_lists.show("store")
        d.leave.SetValue(3)
        d.set_leave()
        move(d, "Milkfish", "store", "keep")
        save(d)
    finally:
        d.Destroy()
    assert rules()["milkfish"]["action"] == "keep"
    sell_the_carp()
    game = sell_the_fish(monkeypatch, clock, {"Milkfish": 9, "Grass carp": 7})
    assert game.bag == {"Milkfish": 9, "Grass carp": 0}


def test_a_name_typed_in_another_case(frame: Any, monkeypatch: pytest.MonkeyPatch,
                                                   clock: Clock) -> None:
    """A name typed in another case than the game writes it still protects the item."""
    d = open_window(frame, monkeypatch)
    try:
        add(d, monkeypatch, "  MILKFISH ")
        save(d)
    finally:
        d.Destroy()
    sell_the_carp()
    game = sell_the_fish(monkeypatch, clock, {"Milkfish": 4, "Grass carp": 7})
    assert game.bag == {"Milkfish": 4, "Grass carp": 0}


def test_adding_a_name_already_sorted_does_not_move_it(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    put_rules({"milkfish": {"action": "sell", "keep": 2}})
    d = open_window(frame, monkeypatch)
    try:
        add(d, monkeypatch, "Milkfish")
        save(d)
    finally:
        d.Destroy()
    assert rules() == {"milkfish": {"action": "sell", "keep": 2}}


def test_an_empty_name_adds_nothing(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    d = open_window(frame, monkeypatch)
    try:
        add(d, monkeypatch, "   ")
        save(d)
    finally:
        d.Destroy()
    assert rules() == {}


def test_a_rule_from_a_newer_version_is_not_dropped(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    put_rules({"milkfish": {"action": "something new", "keep": 0}, "grass carp": {"keep": 4}})
    d = open_window(frame, monkeypatch)
    try:
        save(d)
    finally:
        d.Destroy()
    assert rules() == {"milkfish": {"action": "something new", "keep": 0}, "grass carp": {"keep": 4}}


def test_a_run_saving_what_it_learnt_leaves_a_new_keep_choice(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    with_fish_in_the_scan()
    held_by_a_run = settings.load_profile(WHO)
    d = open_window(frame, monkeypatch)
    try:
        move(d, "Milkfish", "keep", "store")
        move(d, "Milkfish", "store", "keep")
        save(d)
    finally:
        d.Destroy()
    held_by_a_run["hearth_home"] = "Tulip City"
    settings.save_profile(WHO, held_by_a_run)
    assert "milkfish" in rules()


def test_export_and_import_carry_the_keep_choice(tmp_path: Path) -> None:
    put_rules({"milkfish": {"action": "keep", "keep": 0}})
    path = str(tmp_path / "Hero.unclefarmer-profile.json")
    settings.export_profile(WHO, path)
    _source, got = settings.read_profile_export(path)
    settings.import_profile("Bob", got)
    assert rules("Bob") == {"milkfish": {"action": "keep", "keep": 0}}
    with open(path, encoding="utf-8") as f:
        assert json.load(f)["settings"]["bag_rules"]


def test_replacing_the_keep_list_never_takes_a_protection_away(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Another character without a choice for the item: ours stays (their default is "keep" too)."""
    put_rules({"milkfish": {"action": "keep", "keep": 0}})
    d = open_window(frame, monkeypatch)
    try:
        d.copy_parts({"bag_rules": {"grass carp": {"action": "keep", "keep": 0}}}, ["keep"], replace=True)
        save(d)
    finally:
        d.Destroy()
    assert set(rules()) == {"milkfish", "grass carp"}


def test_a_character_without_choices_takes_nothing_from_another(frame: Any, monkeypatch: pytest.MonkeyPatch,
                                                                clock: Clock) -> None:
    put_rules({"milkfish": {"action": "keep", "keep": 0}}, "Bob")
    put_rules({"milkfish": {"action": "sell", "keep": 0}, "grass carp": {"action": "sell", "keep": 0}})
    game = sell_the_fish(monkeypatch, clock, {"Milkfish": 4, "Grass carp": 7})
    assert game.bag == {"Milkfish": 0, "Grass carp": 0}


def test_the_buyer_takes_nothing_when_all_is_kept(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    put_rules({"milkfish": {"action": "keep", "keep": 0}, "grass carp": {"action": "keep", "keep": 0}})
    game = sell_the_fish(monkeypatch, clock, {"Milkfish": 4, "Grass carp": 7})
    assert game.bag == {"Milkfish": 4, "Grass carp": 7}


def test_a_refused_sale_never_reaches_a_kept_item(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    """The game takes none of the other fish: the sale stops there; the kept one was never asked for."""
    put_rules({"milkfish": {"action": "keep", "keep": 0}, "grass carp": {"action": "sell", "keep": 0}})
    asked: list[str] = []
    game = sell_the_fish(monkeypatch, clock, {"Milkfish": 4, "Grass carp": 7}, refused=asked)
    assert game.bag == {"Milkfish": 4, "Grass carp": 7}
    assert len(asked) == 1 and "Milkfish" not in asked[0]


# ---------------------------------------------------------------- copy, add, the number left
@pytest.mark.parametrize("action", ["sell", "store", "throw"])
def test_replacing_keep_with_a_character_who_sorted_the_item_elsewhere(
        frame: Any, monkeypatch: pytest.MonkeyPatch, clock: Clock, action: str) -> None:
    """Only the Keep list is replaced: the item kept here must not end up unprotected."""
    put_rules({"milkfish": {"action": "keep", "keep": 0}})
    d = open_window(frame, monkeypatch)
    try:
        d.copy_parts({"bag_rules": {"milkfish": {"action": action, "keep": 0}}}, ["keep"], replace=True)
        save(d)
    finally:
        d.Destroy()
    game = sell_the_fish(monkeypatch, clock, {"Milkfish": 4, "Grass carp": 7})
    assert game.bag["Milkfish"] == 4, rules()


def test_adding_by_name_an_item_already_shown_in_keep_protects_it(
        frame: Any, monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    with_fish_in_the_scan()
    d = open_window(frame, monkeypatch)
    try:
        add(d, monkeypatch, "Milkfish")
        save(d)
    finally:
        d.Destroy()
    assert rules() == {"milkfish": {"action": "keep", "keep": 0}}


def test_the_number_left_now_outlives_a_trip_through_keep(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    put_rules({"milkfish": {"action": "sell", "keep": 3}})
    with_fish_in_the_scan()
    d = open_window(frame, monkeypatch)
    try:
        move(d, "Milkfish", "sell", "keep")
        save(d)
    finally:
        d.Destroy()
    assert rules() == {"milkfish": {"action": "keep", "keep": 3}}
