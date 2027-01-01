"""The bank income and pet rebirth chores (engine/chores.py): what is written down is what the game
answered - money that reached the bag, its words, or the pet page's own count of free rebirths left."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

import pytest
from conftest import as_bot

from test_chores import Action, Entry, Game, bank_pages, cfg, trainer_pages, world as world  # noqa: F401
from unclefarmer.engine import chores, town
from unclefarmer.engine.botparts.base import Respawned

CARD = "VIP And Income monthly card"


class CardGame(Game):
    """The bank as the game shows it: each card's "get income" has a command of its own."""

    cmds: list[int] = []

    def dialog(self) -> dict[str, Any]:
        d = super().dialog()
        if d["open"]:
            number = iter(self.cmds)
            for row in d["top"]["rows"]:
                if row[0]["text"] == "get income":
                    row[0]["cmd"] = [5, next(number)]
        return d


def card_bank(game: type[Game], answers: list[Action | None], deposit: Action | None | bool = False,
              welcome: str = "Hero, welcome, you have 327 diamonds in the bank") -> Game:
    """A bank whose cards stay listed once collected, as the game's do: card i answers with answers[i]."""
    main: list[Entry] = [(welcome, None)]
    if deposit is not False:
        main.append(("get deposit income", cast("Action | None", deposit)))
    main.append(("Value Product", "value"))
    cards: list[Entry] = [(CARD, None)]
    cards += [("get income", answer) for answer in answers]
    return game({"bank": main, "value": cards}, {"bank": "bank"})


def pays(amount: int, got: list[int] | None = None, card: int = 0) -> Action:
    def act(g: Game) -> None:
        g.arnebia += amount
        if got is not None:
            got.append(card)
    return act


def says(text: str) -> Action:
    return lambda g: g.say(text)


def bank(g: Game, check_only: bool = False) -> str:
    return chores.run(as_bot(g), cfg(bank=True), check_only=check_only)[0][1]


def done() -> bool:
    return "bank" in chores.done_today("Hero")


# ---------------------------------------------------------------------------------------- the cards
@pytest.mark.parametrize("cmds", [[17240, 17241], [17240, 17240], []])
def test_every_card_is_collected_when_its_entry_stays_listed(world: type[Game], cmds: list[int]) -> None:
    got: list[int] = []
    g = card_bank(world, [pays(100, got, 1), pays(200, got, 2)])
    if cmds:
        g.__class__ = CardGame
        cast(CardGame, g).cmds = cmds
    note = bank(g)
    assert got == [1, 2] and note == "Value Product incomes collected: 2 (+300 arnebia)" and done()


def test_a_card_is_known_by_its_command_when_the_page_reorders_them(world: type[Game]) -> None:
    got: list[int] = []
    order = [17240, 17241]

    def collect(cmd: int) -> Action:
        def act(g: Game) -> None:
            got.append(cmd)
            g.arnebia += 100
            order.append(order.pop(order.index(cmd)))        # a collected card moves to the end
        return act

    class Moving(Game):
        def dialog(self) -> dict[str, Any]:
            d = super().dialog()
            if d["open"] and d["top"]["rows"][0][0]["text"] == CARD:
                for row, cmd in zip(d["top"]["rows"][1:], order):
                    row[0]["cmd"] = [5, cmd]
            return d
    value: Callable[[Game], list[Entry]] = lambda h: [(CARD, None), *(("get income", collect(c)) for c in order)]
    g = Moving({"bank": [("Value Product", "value")], "value": value}, {"bank": "bank"})
    bank(g)
    assert got == [17240, 17241]


def test_a_card_with_no_answer_leaves_the_bank_due_and_the_next_run_settles_it(world: type[Game]) -> None:
    g = card_bank(world, [pays(100), None])                      # the second: no money, not a word
    note = bank(g)
    assert "incomes collected: 1 (+100 arnebia)" in note
    assert "incomes not collected: 1 (no answer from the game)" in note and not done()
    value = cast("list[Entry]", g.pages["value"])
    value[1:] = [("get income", says("You have gotten the income of this value product today"))] * 2
    assert bank(g) == "Value Product incomes already collected today: 2" and done()


def test_a_card_the_game_refuses_leaves_the_bank_due_with_its_words(world: type[Game]) -> None:
    g = card_bank(world, [says("Your bag is full")])
    assert "not collected: 1 (Your bag is full)" in bank(g) and not done()


def test_a_card_that_cannot_be_chosen_is_not_counted(world: type[Game]) -> None:
    class Invited(Game):
        def choose(self, pattern: str, nth: int = 0) -> dict[str, Any] | None:
            if "get income" in pattern:
                self.page = None                # as the real choose does when an invite comes over the menu
                return None
            return super().choose(pattern, nth)
    g = card_bank(Invited, [pays(100)])
    assert "its entry couldn't be chosen" in bank(g) and not done()


def test_money_that_comes_after_a_moment_is_still_seen(world: type[Game]) -> None:
    g = card_bank(world, [None])
    due: list[float] = []
    cast("list[Entry]", g.pages["value"])[1] = ("get income", lambda h: due.append(h.clock.time() + 2.0))
    rows = g.bag_rows

    def bag_rows() -> list[dict[str, Any]]:
        while due and g.clock.time() >= due[0]:
            due.pop(0)
            g.arnebia += 700
        return rows()
    g.bag_rows = bag_rows  # type: ignore[method-assign]
    assert bank(g) == "Value Product incomes collected: 1 (+700 arnebia)" and done()


def test_an_unread_bag_is_never_taken_for_money_that_came(world: type[Game]) -> None:
    g = card_bank(world, [None])
    g.bag_unread = True  # type: ignore[attr-defined]
    assert "not collected: 1" in bank(g) and not done()


@pytest.mark.parametrize("said,written", [("You don't have any value product", True), ("You act too fast", False)])
def test_a_value_product_page_answered_in_words(world: type[Game], said: str, written: bool) -> None:
    g = world({"bank": [("Hero, welcome, you have 5 diamonds in the bank", None), ("Value Product", says(said))]},
              {"bank": "bank"})
    note = bank(g)
    assert done() is written and (said in note) is written
    assert g.chosen.count("Value Product") == (1 if written else town.SECTION_ASKS)


def test_a_question_over_the_value_product_page_is_not_the_page(world: type[Game]) -> None:
    g = world({"bank": [("Value Product", "invite")], "invite": [("Join the team?", None), ("yes", None), ("no", None)]},
              {"bank": "bank"})
    assert bank(g) == "the Value Product list didn't come" and not done()
    assert "yes" not in g.chosen


def test_a_bank_that_does_not_come_back_keeps_what_was_collected(world: type[Game]) -> None:
    g = card_bank(world, [pays(100), pays(200)])
    main = cast("list[Entry]", g.pages["bank"])
    g.pages["bank"] = lambda h: main if h.arnebia == 100000 else [("Hero invites you", None)]
    note = bank(g)
    assert "incomes collected: 1 (+100 arnebia)" in note and "the bank's menu didn't come" in note and not done()


# ---------------------------------------------------------------------------------------- the deposit
def test_the_deposit_income_is_said_with_what_came(world: type[Game]) -> None:
    def deposit(g: Game) -> None:
        g.arnebia += 2500
    g = card_bank(world, [], deposit)
    assert bank(g) == "collected the deposit income: +2500 arnebia" and done()


def test_no_money_and_not_a_word_is_not_collected(world: type[Game]) -> None:
    g = card_bank(world, [], None)
    assert bank(g) == "no deposit income came in, and the game said nothing" and not done()


@pytest.mark.parametrize("said,written", [("You have gotten your deposit income today", True),
                                          ("The bank is busy, try later", False)])
def test_the_deposit_income_answered_in_words(world: type[Game], said: str, written: bool) -> None:
    g = card_bank(world, [], says(said))
    assert bank(g) == "no deposit income came in: " + said and done() is written


def test_an_empty_deposit_has_no_income_to_wait_for(world: type[Game]) -> None:
    g = card_bank(world, [], None, welcome="Hero, welcome, you have 0 diamonds in the bank")
    assert bank(g) == "no deposit in the bank, so no deposit income" and done()


def test_a_deposit_that_cannot_be_chosen_stays_due(world: type[Game]) -> None:
    class Invited(Game):
        def choose(self, pattern: str, nth: int = 0) -> dict[str, Any] | None:
            if "deposit" in pattern:
                self.page = None
                return None
            return super().choose(pattern, nth)
    g = card_bank(Invited, [pays(100)], pays(5))
    note = bank(g)
    assert "the deposit income couldn't be chosen" in note and "collected: 1" in note and not done()


def test_a_window_that_is_not_the_banks_is_asked_again_and_never_done(world: type[Game]) -> None:
    g = world({"bank": [("Hero invites you to something", None), ("yes", None), ("no", None)]}, {"bank": "bank"})
    assert bank(g) == "the bank's menu didn't come" and not done()
    assert g.talked.count("bank") == town.SECTION_ASKS and g.chosen == []


def test_a_bank_with_nothing_listed_is_done(world: type[Game]) -> None:
    g = world({"bank": [("Hero, welcome, you have no deposit in the bank", None), ("deposit diamonds", None)]},
              {"bank": "bank"})
    assert bank(g) == "nothing to collect today" and done()


# ---------------------------------------------------------------------------------------- cut short
@pytest.mark.parametrize("cut", ["stop", "death"])
def test_a_bank_run_cut_short_is_not_written_down(world: type[Game], cut: str) -> None:
    def stop(g: Game) -> None:
        g.arnebia += 100
        if cut == "death":
            raise Respawned()
        g.stop_event.set()
        raise chores.Stopped("stopped by you", final=True)
    g = card_bank(world, [stop, pays(200)])
    with pytest.raises((chores.Stopped, Respawned)):
        bank(g)
    assert not done()


def test_an_income_collected_as_the_day_turns_is_not_written_for_the_new_one(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    day = ["2026-11-01"]
    monkeypatch.setattr(chores.daily, "game_day", lambda: day[0])

    def late(g: Game) -> None:
        g.arnebia += 100
        day[0] = "2026-11-02"
    g = card_bank(world, [late])
    bank(g)
    assert chores.done_today("Hero") == {} and chores.due("Hero", cfg(bank=True)) == ["bank"]


def test_check_only_after_collecting_says_start_would_leave_it(world: type[Game]) -> None:
    pages, got = bank_pages()
    g = world(pages, {"bank": "bank"})
    bank(g)
    got["cards"] = 0                                        # (the game still lists the entries)
    note = bank(g, check_only=True)
    assert "so Start would leave it" in note and "can be collected" not in note


# ---------------------------------------------------------------------------------------- pet rebirth
def rebirth(g: Game, pet: str = "Pixie mimi", rebirths: int = 2, check_only: bool = False) -> str:
    return chores.run(as_bot(g), cfg(pet_rebirth=True, pet=pet, rebirths=rebirths), check_only=check_only)[0][1]


def reborn() -> bool:
    return "pet_rebirth" in chores.done_today("Hero")


def trainer(game: type[Game], free: int = 2) -> tuple[Game, dict[str, int]]:
    pages, state = trainer_pages(free)
    return game(pages, {"pet_trainer": "trainer"}), state


def press_does(g: Game, action: Action | None) -> None:
    """The free entry of the pet's page does `action` instead of a rebirth."""
    page = g.pages["pet"]
    assert callable(page)
    g.pages["pet"] = lambda h: [(t, action if "free Pet Rebirth" in t else n) for t, n in page(h)]


@pytest.mark.parametrize("said,why", [("You can't do that now", "You can't do that now"),
                                      ("", "no answer from the game")])
def test_a_rebirth_the_game_does_not_make_is_not_counted(world: type[Game], said: str, why: str) -> None:
    g, state = trainer(world)
    press_does(g, says(said) if said else None)
    note = rebirth(g)
    assert note == "the game didn't make the rebirth of Pixie mimi: " + why
    assert g.chosen.count("You still have 2 free Pet Rebirth times today; press here to Rebirth") == 1
    assert not reborn() and chores.made_today("Hero", "pet_rebirth").n == 0 and state["rebirths"] == 0


def test_a_pet_page_that_never_showed_is_not_no_free_rebirth_left(world: type[Game]) -> None:
    g, state = trainer(world)
    g.pages["pet"] = [("Pet name: Pixie>><< mimi", None)]       # neither a free rebirth nor one for diamonds
    assert rebirth(g) == "Pixie mimi's rebirth page didn't come" and not reborn() and state["free"] == 2


def test_an_empty_pet_list_is_not_a_missing_pet(world: type[Game]) -> None:
    g, _state = trainer(world)
    g.pages["pets"] = [("Please choose a pet", None)]
    assert rebirth(g) == "the Pet Trainer's list of pets didn't come" and not reborn()


def test_the_fee_entry_alone_means_none_is_left(world: type[Game]) -> None:
    g, state = trainer(world, free=0)
    assert rebirth(g) == "Pixie mimi: no free rebirth left today" and reborn() and state["rebirths"] == 0
    assert chores.made_today("Hero", "pet_rebirth").n == 0      # none of them the bot's


def test_a_page_that_says_none_are_free_is_never_pressed(world: type[Game]) -> None:
    g, _state = trainer(world)
    g.pages["pet"] = [("You still have 0 free Pet Rebirth times today; press here to Rebirth", None)]
    assert rebirth(g) == "Pixie mimi: no free rebirth left today" and len(g.chosen) == 2


@pytest.mark.parametrize("want", [1, 2])
def test_a_rebirth_made_by_hand_is_not_counted_in_the_number_set(world: type[Game], want: int) -> None:
    g, state = trainer(world, free=1)                 # one of the two is used already, by hand
    assert rebirth(g, rebirths=want) == "Pixie mimi: free rebirths used: 1, assets 200 -> 201"
    assert state["rebirths"] == 1 and reborn()


def test_one_wanted_never_becomes_two_after_a_death_between_press_and_check(world: type[Game]) -> None:
    g, state = trainer(world)
    page = g.pages["pet"]
    assert callable(page)

    def die(h: Game) -> None:
        state.update(free=1, rebirths=1)
        raise Respawned()
    g.pages["pet"] = lambda h: [(t, die if "free Pet Rebirth" in t and not state["rebirths"] else n)
                                for t, n in page(h)]
    with pytest.raises(Respawned):
        rebirth(g, rebirths=1)
    assert not reborn()
    assert rebirth(g, rebirths=1) == "Pixie mimi: nothing rebirthed now - free rebirths already used today: 1"
    assert state["rebirths"] == 1 and reborn()


def test_a_trainer_that_cannot_be_spoken_to_after_the_press_is_reported(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    g, state = trainer(world)
    real = town.visit

    def visit(b: Any, *args: Any, **kwargs: Any) -> Any:
        if state["rebirths"] == 2:
            raise chores.Stopped("couldn't talk to Pet Trainer")
        return real(b, *args, **kwargs)
    monkeypatch.setattr(town, "visit", visit)
    note = rebirth(g)
    assert note == ("Pixie mimi: free rebirths used: 1, assets 200 -> not read; a rebirth of Pixie mimi was pressed "
                    "but couldn't be checked: couldn't talk to Pet Trainer")
    assert not reborn() and "None" not in note


def test_a_stop_while_checking_is_a_stop(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    g, state = trainer(world)
    real = town.visit

    def visit(b: Any, *args: Any, **kwargs: Any) -> Any:
        if state["rebirths"]:
            g.stop_event.set()
            raise chores.Stopped("stopped by you", final=True)
        return real(b, *args, **kwargs)
    monkeypatch.setattr(town, "visit", visit)
    with pytest.raises(chores.Stopped):
        rebirth(g)
    assert not reborn()


def test_a_rebirth_checked_after_the_day_turned_is_not_judged(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    day = ["2026-11-01"]
    monkeypatch.setattr(chores.daily, "game_day", lambda: day[0])
    g, state = trainer(world)
    press_does(g, lambda h: day.__setitem__(0, "2026-11-02"))
    note = rebirth(g)
    assert "couldn't be checked: a new game day began meanwhile" in note and "didn't make" not in note
    assert chores.done_today("Hero") == {} and state["rebirths"] == 0


def test_check_only_says_the_pet_taken_and_presses_nothing(world: type[Game]) -> None:
    g, state = trainer(world)
    note = rebirth(g, pet="mimi", check_only=True)
    assert note == ("Pixie mimi: assets 200; You still have 2 free Pet Rebirth times today; press here to Rebirth")
    assert state["rebirths"] == 0 and chores.made_today("Hero", "pet_rebirth").n == 0


# ---------------------------------------------------------------------------------------- which pet
def pets_listed(g: Game, *names: str) -> list[str]:
    """The trainer lists these pets; which were chosen."""
    picked: list[str] = []

    def pick(name: str) -> Action:
        def act(_g: Game) -> str:
            picked.append(name)
            return "pet"
        return act
    g.pages["pets"] = [("Please choose a pet", None), *((name, pick(name)) for name in names)]
    return picked


def test_the_unnamed_frog_is_taken_for_frog_though_a_named_one_is_listed_first(world: type[Game]) -> None:
    g, _state = trainer(world)
    picked = pets_listed(g, "Frog>><< tok", "Frog>><< ")
    assert rebirth(g, pet="Frog").startswith("Frog: free rebirths used: 2")
    assert set(picked) == {"Frog>><< "}


def test_a_given_name_comes_before_a_kind(world: type[Game]) -> None:
    g, _state = trainer(world)
    picked = pets_listed(g, "Pixie>><< tok", "Frog>><< pixie")
    assert rebirth(g, pet="Pixie").startswith("Frog pixie: ")
    assert set(picked) == {"Frog>><< pixie"}


def several(n: int, pet: str, pets: str) -> str:
    return ("%d pets answer to \"%s\": none rebirthed. Name the pet in the game, or type its full name in "
            "Daily chores (pets: %s)" % (n, pet, pets))


@pytest.mark.parametrize("check_only", [False, True])
def test_two_pets_that_answer_the_choice_are_not_rebirthed(world: type[Game], check_only: bool) -> None:
    g, state = trainer(world)
    picked = pets_listed(g, "Frog>><< tok", "Frog>><< bob")
    assert rebirth(g, pet="Frog", check_only=check_only) == several(2, "Frog", "Frog tok, Frog bob")
    assert picked == [] and state["rebirths"] == 0 and not reborn()


def test_two_identical_pets_are_not_rebirthed(world: type[Game]) -> None:
    g, state = trainer(world)
    picked = pets_listed(g, "Frog>><< ", "Frog>><< ")
    assert rebirth(g, pet="Frog") == several(2, "Frog", "Frog")
    assert picked == [] and state["rebirths"] == 0 and not reborn()


def test_a_full_name_picks_one_of_two_alike_kinds(world: type[Game]) -> None:
    g, state = trainer(world)
    picked = pets_listed(g, "Frog>><< tok", "Frog>><< bob")
    assert rebirth(g, pet="Frog bob").startswith("Frog bob: free rebirths used: 2") and state["rebirths"] == 2
    assert set(picked) == {"Frog>><< bob"}


def test_the_only_pet_of_its_kind_needs_no_name(world: type[Game]) -> None:
    g, state = trainer(world)
    pets_listed(g, "Pixie>><< mimi", "Frog>><< ")
    assert rebirth(g, pet="Frog").startswith("Frog: free rebirths used: 2") and state["rebirths"] == 2


def test_an_unnamed_pet_is_found_by_the_kind_the_scan_shortens(world: type[Game]) -> None:
    g, state = trainer(world)
    picked = pets_listed(g, "Frog>><< eagle max", "Wild Eagle>><< ")
    assert rebirth(g, pet="Eagle").startswith("Wild Eagle: free rebirths used: 2") and state["rebirths"] == 2
    assert set(picked) == {"Wild Eagle>><< "}


@pytest.mark.parametrize("scanned", [["Eagle bob"], []])
def test_a_typed_name_two_pets_answer_is_refused(world: type[Game], scanned: list[str]) -> None:
    g, state = trainer(world)
    g.p["scan"] = {"pets": scanned}
    picked = pets_listed(g, "Eagle>><< bob", "Wild Eagle>><< ")
    assert rebirth(g, pet="Eagle") == several(2, "Eagle", "Eagle bob, Wild Eagle")
    assert picked == [] and state["rebirths"] == 0 and not reborn()


def test_a_pet_picked_in_the_list_is_the_one_taken(world: type[Game]) -> None:
    g, state = trainer(world)
    g.p["scan"] = {"pets": ["Eagle bob", "Eagle "]}           # the list shows the unnamed Wild Eagle as "Eagle"
    picked = pets_listed(g, "Eagle>><< bob", "Wild Eagle>><< ")
    assert rebirth(g, pet="Eagle").startswith("Wild Eagle: free rebirths used: 2") and state["rebirths"] == 2
    assert set(picked) == {"Wild Eagle>><< "}


def test_two_pets_the_list_writes_alike_are_not_rebirthed(world: type[Game]) -> None:
    g, state = trainer(world)
    g.p["scan"] = {"pets": ["Eagle ", "Eagle "]}
    picked = pets_listed(g, "Eagle>><< ", "Wild Eagle>><< ")
    assert rebirth(g, pet="Eagle") == several(2, "Eagle", "Eagle, Wild Eagle")
    assert picked == [] and state["rebirths"] == 0


def test_the_full_name_of_a_shortened_kind_takes_the_unnamed_pet(world: type[Game]) -> None:
    g, state = trainer(world)
    picked = pets_listed(g, "Eagle>><< bob", "Wild Eagle>><< ")
    assert rebirth(g, pet="Wild Eagle").startswith("Wild Eagle: free rebirths used: 2") and state["rebirths"] == 2
    assert set(picked) == {"Wild Eagle>><< "}


def test_how_many_answer_and_could_be_meant() -> None:
    pick = chores.pick_pet
    listed = ["Eagle>><< bob", "Wild Eagle>><< "]
    assert pick(listed, "Eagle", ["eagle"]) == ("Wild Eagle>><< ", 1, 1)
    assert pick(listed, "Eagle") == ("Eagle>><< bob", 1, 2)
    assert pick(listed, "Eagle bob", ["Eagle bob", "Eagle "]) == ("Eagle>><< bob", 1, 1)
    assert pick(["Frog>><< ", "Frog>><< "], "Frog", ["Frog "]) == ("Frog>><< ", 2, 2)
    assert pick(["Pixie>><< tok", "Frog>><< pixie"], "Pixie") == ("Frog>><< pixie", 1, 1)
    assert pick(listed, "Dragon", ["Dragon"]) == (None, 0, 0)
    # the list writes them two ways, "Tiger" and "Ice Tiger": the one picked is not refused for the other
    tigers = ["Ice Tiger>><< ", "Wild Tiger>><< "]
    assert pick(tigers, "Tiger", ["Tiger ", "Ice Tiger "]) == ("Wild Tiger>><< ", 1, 1)
    assert pick(tigers, "Ice Tiger", ["Tiger ", "Ice Tiger "]) == ("Ice Tiger>><< ", 1, 1)
    assert pick(tigers, "Tiger", ["Tiger ", "Tiger "]) == ("Ice Tiger>><< ", 2, 2)     # alike: none taken


def test_a_shortened_kind_two_kinds_answer_takes_neither(world: type[Game]) -> None:
    g, state = trainer(world)
    pets_listed(g, "Wild Eagle>><< ", "Sea Eagle>><< ")
    assert rebirth(g, pet="Eagle") == several(2, "Eagle", "Wild Eagle, Sea Eagle")
    assert state["rebirths"] == 0 and not reborn()


# ---------------------------------------------------------------------------------------- the window
def test_an_unnamed_pet_is_listed_once_in_the_window(monkeypatch: pytest.MonkeyPatch) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer import settings
    from unclefarmer.gui import chores as gui
    real = settings.load_profile

    def load(name: str) -> dict[str, Any]:
        return {**real(name), "scan": {"pets": ["Frog ", "Frog ", "Pixie mimi", ""]},
                "chores": {"pet_rebirth": True, "pet": "Frog"}}
    monkeypatch.setattr(gui.settings, "load_profile", load)
    app = wx.GetApp() or wx.App(False)
    assert app is not None
    frame = wx.Frame(None)
    d = gui.ChoresDialog(frame, "Hero")
    try:
        listed = [d.pet.GetString(i) for i in range(d.pet.GetCount())]
        assert listed == ["Frog", "Pixie mimi"] and d.pet.GetValue() == "Frog"
    finally:
        d.Destroy()
        frame.Destroy()
