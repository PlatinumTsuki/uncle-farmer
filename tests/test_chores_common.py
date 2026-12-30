"""What all daily chores share (engine/chores.py, engine/runner.py): a second menu that doesn't come
is asked for 3 times in all and never written down as done, chests, rebirths and builds are counted as
they are made, a chore past 00:00 GMT isn't written for the new day, and the chores before farming live
through a death, a lost game and a list that can't be saved."""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import pytest
from conftest import as_bot, returning, stand_in

from test_chores import (EAST, WEST, CLOSED, Action, ChestGame, Entry, Game, Pages, bank_pages, cfg, chest_game,
                         head_pages, site_pages, trainer_pages, world as world)  # noqa: F401
from unclefarmer.engine import activities, chores, restarts, resume
from unclefarmer.engine.botparts.base import GameLost, Respawned
from unclefarmer.engine.runner import CHORE_DEATHS, Run
from unclefarmer.engine.script import Runner


def lost_menu(g: Game, page: str, entry: str, lost: int) -> list[int]:
    """The entry of `page` answers with no menu the first `lost` times it is chosen."""
    asked: list[int] = []
    menu = g.pages[page]

    def patched(game: Game) -> list[Entry]:
        rows = menu(game) if callable(menu) else menu

        def choose(action: str | Action | None) -> Callable[[Game], str | None]:
            def act(h: Game) -> str | None:
                asked.append(1)
                if len(asked) <= lost:
                    return None
                return action(h) if callable(action) else action
            return act
        return [(text, choose(nxt)) if text.startswith(entry) else (text, nxt) for text, nxt in rows]
    g.pages[page] = patched
    return asked


# ---------------------------------------------------------------------------------------- second menus
@pytest.mark.parametrize("lost", [1, 2])
def test_a_value_product_list_that_comes_late_is_collected(world: type[Game], lost: int) -> None:
    pages, got = bank_pages()
    g = world(pages, {"bank": "bank"})
    asked = lost_menu(g, "bank", "Value Product", lost)
    out = chores.run(as_bot(g), cfg(bank=True))
    assert len(asked) == lost + 2 and got["cards"] == 2           # (the second card: from the bank again)
    assert "Value Product incomes collected: 2" in out[0][1] and "bank" in chores.done_today("Hero")


def test_a_value_product_list_that_never_comes_leaves_the_bank_due(world: type[Game]) -> None:
    pages, got = bank_pages()
    g = world(pages, {"bank": "bank"})
    asked = lost_menu(g, "bank", "Value Product", 99)
    out = chores.run(as_bot(g), cfg(bank=True))
    assert len(asked) == 3 and got["cards"] == 0
    assert "the Value Product list didn't come" in out[0][1] and "bank" not in chores.done_today("Hero")


def test_a_donation_list_that_never_comes_is_not_already_donated(world: type[Game]) -> None:
    state: dict[str, int] = {}
    g = world(head_pages(state), {"gang_entrance": "gate"})
    asked = lost_menu(g, "Head of inner hall", "Donation", 99)
    out = chores.run(as_bot(g), cfg(donation="10000"))
    assert len(asked) == 3 and state == {}
    assert "donation list didn't come" in out[0][1] and "donation" not in chores.done_today("Hero")


@pytest.mark.parametrize("said,done", [("already donated today", True),
                                       ("you cannot donate on the first day of joining a gang", True)])
def test_a_donation_answer_in_words_is_not_asked_again(world: type[Game], said: str, done: bool) -> None:
    g = world({"Head of inner hall": [("Donation", lambda h: h.say(said))]}, {"gang_entrance": "gate"})
    chores.run(as_bot(g), cfg(donation="10000"))
    assert g.chosen.count("Donation") == 1 and ("donation" in chores.done_today("Hero")) is done


@pytest.mark.parametrize("page,entry,why", [("trainer", "Get Rebirth", "list of pets didn't come"),
                                            ("pets", "Pixie", "rebirth page didn't come")])
def test_a_pet_menu_that_never_comes_leaves_the_rebirth_due(world: type[Game], page: str, entry: str,
                                                            why: str) -> None:
    pages, state = trainer_pages()
    g = world(pages, {"pet_trainer": "trainer"})
    asked = lost_menu(g, page, entry, 99)
    out = chores.run(as_bot(g), cfg(pet_rebirth=True, pet="Pixie mimi"))
    assert len(asked) == 3 and state["rebirths"] == 0
    assert why in out[0][1] and "pet_rebirth" not in chores.done_today("Hero")


def test_a_pet_page_lost_after_the_first_rebirth_leaves_the_second_due(world: type[Game]) -> None:
    pages, state = trainer_pages()
    g = world(pages, {"pet_trainer": "trainer"})
    pets = cast("list[Entry]", g.pages["pets"])
    g.pages["pets"] = lambda h: [(t, None if state["rebirths"] and t.startswith("Pixie") else n) for t, n in pets]
    out = chores.run(as_bot(g), cfg(pet_rebirth=True, pet="Pixie mimi"))
    assert state["rebirths"] == 1 and "couldn't be checked" in out[0][1] and "didn't come" in out[0][1]
    assert "pet_rebirth" not in chores.done_today("Hero")
    g.pages["pets"] = pets
    chores.run(as_bot(g), cfg(pet_rebirth=True, pet="Pixie mimi"))       # the one left, and no more
    assert (state["free"], state["rebirths"]) == (0, 2) and "pet_rebirth" in chores.done_today("Hero")


def test_a_chest_question_that_comes_at_the_third_ask_is_confirmed(world: type[Game]) -> None:
    g = chest_game()
    asked = lost_menu(g, chores.CHEST_OFFICER, "Exchange Contribution Chest", 2)
    chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1))
    assert len(asked) == 3 and g.chests == 1 and "contribution_chests" in chores.done_today("Hero")


def test_a_chest_question_that_never_comes_is_said_and_stays_due(world: type[Game]) -> None:
    g = chest_game()
    asked = lost_menu(g, chores.CHEST_OFFICER, "Exchange Contribution Chest", 99)
    out = chores.run(as_bot(g), cfg(contribution_chests=True))
    assert len(asked) == 3 and g.chests == 0 and "exchange question didn't come" in out[0][1]
    assert "contribution_chests" not in chores.done_today("Hero")
    assert chores.made_today("Hero", "contribution_chests").n == 0


# ---------------------------------------------------------------------------------------- construction
def test_a_construction_place_that_does_not_answer_leaves_it_due(world: type[Game]) -> None:
    g = world({}, {"gang_entrance": "gate"})                       # nobody answers at the posts
    out = chores.run(as_bot(g), cfg(construction=2, build_highlands=False))
    assert "didn't answer" in out[0][1] and "no place took more" not in out[0][1]
    assert "construction" not in chores.done_today("Hero")


def test_a_refusal_said_with_no_menu_leaves_construction_due(world: type[Game]) -> None:
    pages: Pages = {WEST: [(WEST, None)], EAST: [(EAST, None)]}
    g = world(pages, {"gang_entrance": "gate"})
    g.walked = []

    def talk(name: str, at: Any = None, stand: Any = None) -> bool:
        g.say("you can't build now")
        return False
    g.talk = talk  # type: ignore[method-assign]
    out = chores.run(as_bot(g), cfg(construction=2, build_highlands=False))
    assert "you can't build now" in out[0][1] and "construction" not in chores.done_today("Hero")


def test_closed_posts_are_no_trouble(world: type[Game]) -> None:
    pages: Pages = {WEST: [(CLOSED, None)], EAST: [(CLOSED.replace("West", "East"), None)]}
    g = world(pages, {"gang_entrance": "gate"})
    out = chores.run(as_bot(g), cfg(construction=2, build_highlands=False))
    assert "didn't answer" not in out[0][1] and "construction" in chores.done_today("Hero")


# ---------------------------------------------------------------------------------------- the game day
def test_a_chore_that_runs_past_the_reset_is_not_written_for_the_new_day(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    day = ["2026-11-01"]
    monkeypatch.setattr(chores.daily, "game_day", lambda: day[0])
    state: dict[str, int] = {}
    pages = head_pages(state)
    pages["sure"] = [("Yes", lambda h: day.__setitem__(0, "2026-11-02")), ("No", None)]
    g = world(pages, {"gang_entrance": "gate"})
    chores.run(as_bot(g), cfg(donation="10000"))
    assert state == {"donated": 10000} and chores.done_today("Hero") == {}
    assert chores.due("Hero", cfg(donation="10000")) == ["donation"]


def test_yesterdays_entry_is_never_written_over_todays_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chores.daily, "game_day", lambda: "2026-11-02")
    chores.mark("Hero", "bank", "today")
    chores.mark("Hero", "donation", "yesterday", "2026-11-01")
    assert set(chores.done_today("Hero")) == {"bank"}


# ---------------------------------------------------------------------------------------- counted chores
def late_chests(g: ChestGame, after: float) -> None:
    """A confirmed chest reaches the bag only `after` seconds later."""
    came: list[float] = []
    question = cast("list[Entry]", g.pages["question"])
    g.pages["question"] = [(t, (lambda h: came.append(h.clock.time() + after)) if t == "Confirm" else n)
                           for t, n in question]
    rows = g.bag_rows

    def bag_rows() -> list[dict[str, Any]]:
        g.chests = sum(1 for at in came if at <= g.clock.time())
        return rows()
    g.bag_rows = bag_rows  # type: ignore[method-assign]


def test_a_slow_chest_is_counted_and_no_second_one_is_exchanged(world: type[Game]) -> None:
    g = chest_game()
    late_chests(g, 60.0)
    out = chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1))
    assert "no chest was seen" in out[0][1] and "contribution_chests" not in chores.done_today("Hero")
    again = chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1))
    assert g.chosen.count("Confirm") == 1 and again[0][1] == "Contribution Chests exchanged today: 1"
    assert "contribution_chests" in chores.done_today("Hero")


def test_a_bag_that_cannot_be_read_never_counts_an_old_chest_as_new(world: type[Game]) -> None:
    g = chest_game(left=9)
    g.pages["question"] = [("requires 5000 contributions", None), ("Confirm", None), ("Cancel", None)]
    g.chests = 3                                      # chests of another day, and the exchange gives none
    g.bag_unread = True  # type: ignore[attr-defined]
    out = chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1))
    assert "no chest was seen" in out[0][1] and "contribution_chests" not in chores.done_today("Hero")


def silent_chests(spends: int = 0, says: str = "", age: int = 0) -> ChestGame:
    """A Confirm that gives no chest: it may take `spends` contribution, and say `says`. The sheet the
    bot reads after it is `age` seconds old."""
    g = chest_game(left=9)
    g.contribution = 12000

    def confirm(h: Game) -> None:
        assert isinstance(h, ChestGame) and h.contribution is not None
        h.contribution -= spends
        if says:
            h.say(says)
    question = cast("list[Entry]", g.pages["question"])
    g.pages["question"] = [question[0], ("Confirm", confirm), question[2]]
    if age:
        read = g.refresh_sheet
        g.refresh_sheet = lambda force=False: {**(read(force) or {}), "age": age}  # type: ignore[method-assign]
    return g


@pytest.mark.parametrize("said,why", [("", "no chest came and no contribution was spent"),
                                      ("Your level is too low", "no chest came and no contribution was spent"),
                                      ("overweight", "the bag is too heavy for more")])
def test_an_exchange_that_spent_nothing_is_not_counted(world: type[Game], said: str, why: str) -> None:
    g = silent_chests(says=said)
    for _run in range(3):                        # never "exchanged", however often it is run
        out = chores.run(as_bot(g), cfg(contribution_chests=True))
        assert out[0][1].startswith("Contribution Chests exchanged today: 0; " + why), out
    assert chores.made_today("Hero", "contribution_chests").n == 0
    assert "contribution_chests" not in chores.done_today("Hero") and g.chosen.count("Confirm") == 3


@pytest.mark.parametrize("spends,says,age", [(5000, "", 0),            # spent, the chest still to come
                                             (5000, "overweight", 0),
                                             (0, "", 60)])              # an old sheet tells nothing
def test_an_exchange_that_may_have_cost_is_counted(world: type[Game], spends: int, says: str, age: int) -> None:
    g = silent_chests(spends=spends, says=says, age=age)
    out = chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1))
    assert "no chest was seen" in out[0][1] and chores.made_today("Hero", "contribution_chests").n == 1
    chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1))
    assert g.chosen.count("Confirm") == 1


def test_a_heavy_bag_is_heeded_when_the_sheet_cannot_be_read(world: type[Game]) -> None:
    g = silent_chests(says="overweight")
    g.refresh_sheet = lambda force=False: None  # type: ignore[method-assign]
    out = chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1))
    assert "too heavy" in out[0][1] and chores.made_today("Hero", "contribution_chests").n == 0


@pytest.mark.parametrize("cut", ["stop", "death", "lost game"])
def test_a_cut_while_the_sheet_says_what_was_spent_counts_the_exchange(world: type[Game], cut: str) -> None:
    g = silent_chests(spends=5000)
    read = g.refresh_sheet

    def sheet(force: bool = False) -> dict[str, Any] | None:
        if "Confirm" in g.chosen:
            if cut == "death":
                raise Respawned()
            if cut == "lost game":
                raise GameLost("gone")
            g.stop_event.set()
            raise chores.Stopped("stopped by you", final=True)
        return read(force)
    g.refresh_sheet = sheet  # type: ignore[method-assign]
    with pytest.raises((chores.Stopped, Respawned)):
        chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1))
    assert chores.made_today("Hero", "contribution_chests").n == 1


@pytest.mark.parametrize("cut", ["stop", "death", "lost game"])
def test_a_chest_run_cut_after_confirm_never_makes_one_too_many(world: type[Game], cut: str) -> None:
    g = chest_game()

    def confirmed(h: Game) -> None:
        assert isinstance(h, ChestGame)
        h.chests += 1
        if cut == "death":
            raise Respawned()
        if cut == "lost game":
            raise GameLost("gone")
        h.stop_event.set()
        raise chores.Stopped("stopped by you", final=True)
    question = g.pages["question"]
    assert isinstance(question, list)
    g.pages["question"] = [question[0], ("Confirm", confirmed), question[2]]
    with pytest.raises((chores.Stopped, Respawned)):
        chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1))
    g.stop_event.clear()
    chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1))
    assert g.chests == 1 and "contribution_chests" in chores.done_today("Hero")


def test_a_stop_before_confirm_counts_nothing(world: type[Game]) -> None:
    g = chest_game()

    def stop(h: Game) -> None:
        h.stop_event.set()
        raise chores.Stopped("stopped by you", final=True)
    g.pages[chores.CHEST_OFFICER] = [("Exchange Contribution Chest", stop)]
    with pytest.raises(chores.Stopped):
        chores.run(as_bot(g), cfg(contribution_chests=True))
    assert chores.made_today("Hero", "contribution_chests").total == 0


def test_a_raised_chest_number_makes_the_rest_the_same_day(world: type[Game]) -> None:
    g = chest_game()
    chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1))
    assert chores.due("Hero", cfg(contribution_chests=True, chest_count=1)) == []
    assert chores.due("Hero", cfg(contribution_chests=True, chest_count=2)) == ["contribution_chests"]
    out = chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=2))
    assert g.chests == 2 and out[0][1] == "Contribution Chests exchanged today: 2"


def test_a_mark_without_a_count_stays_done(world: type[Game]) -> None:
    chores.mark("Hero", "contribution_chests", "got 1 Contribution Chests")     # an older version's
    g = chest_game()
    out = chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=2))
    assert out == [("contribution_chests", "already done today")] and g.chests == 0


def test_a_rebirth_made_before_a_stop_is_not_made_twice(world: type[Game]) -> None:
    pages, state = trainer_pages()
    g = world(pages, {"pet_trainer": "trainer"})
    pet = g.pages["pet"]
    assert callable(pet)

    def stopping(h: Game) -> list[Entry]:
        def press(action: Any) -> Callable[[Game], str | None]:
            def act(k: Game) -> str | None:
                action(k)
                k.stop_event.set()
                raise chores.Stopped("stopped by you", final=True)
            return act
        return [(t, press(n) if "free Pet Rebirth" in t else n) for t, n in pet(h)]
    g.pages["pet"] = stopping
    with pytest.raises(chores.Stopped):
        chores.run(as_bot(g), cfg(pet_rebirth=True, pet="Pixie mimi", rebirths=1))
    g.stop_event.clear()
    g.pages["pet"] = pet
    out = chores.run(as_bot(g), cfg(pet_rebirth=True, pet="Pixie mimi", rebirths=1))
    assert state["rebirths"] == 1
    assert out[0][1] == "Pixie mimi: nothing rebirthed now - free rebirths already used today: 1"
    chores.run(as_bot(g), cfg(pet_rebirth=True, pet="Pixie mimi", rebirths=2))
    assert state["rebirths"] == 2


def test_a_build_of_an_earlier_run_counts_and_its_place_is_left(world: type[Game]) -> None:
    pages, builds = site_pages({WEST: 1, EAST: 1})
    g = world(pages, {"gang_entrance": "gate"})
    chores.run(as_bot(g), cfg(construction=1, build_highlands=False))
    assert builds == {WEST: 1}
    out = chores.run(as_bot(g), cfg(construction=1, build_highlands=False))
    assert builds == {WEST: 1} and out == [("construction", "already done today")]
    g.talked.clear()
    out = chores.run(as_bot(g), cfg(construction=2, build_highlands=False))
    assert builds == {WEST: 1, EAST: 1} and out[0][1] == "builds made: 2" and WEST not in g.talked


def test_check_only_says_what_is_already_done(world: type[Game]) -> None:
    g = chest_game()
    chores.run(as_bot(g), cfg(contribution_chests=True))
    g.chests = 0                                        # (the game still lists the entry)
    out = chores.run(as_bot(g), cfg(contribution_chests=True), check_only=True)
    assert "already done today, so Start would leave it" in out[0][1]


def test_check_only_counts_what_a_cut_run_made(world: type[Game]) -> None:
    chores.note_made(as_bot(world({}, {})), "contribution_chests", chores.daily.game_day())
    g = chest_game()
    out = chores.run(as_bot(g), cfg(contribution_chests=True, chest_count=1), check_only=True)
    assert "so Start would leave it" in out[0][1] and g.chests == 0


def test_a_build_of_our_own_is_not_counted_again_as_already_made(world: type[Game]) -> None:
    b = as_bot(world({}, {}))
    day = chores.daily.game_day()
    chores.note_made(b, "construction", day, WEST)
    chores.note_made(b, "construction", day, WEST, used=True)
    chores.note_made(b, "construction", day, EAST, used=True)
    made = chores.made_today("Hero", "construction")
    assert (made.n, made.places, made.used, made.total) == (1, (WEST,), (EAST,), 2)


# ---------------------------------------------------------------------------------------- the list, speech
def test_a_list_that_cannot_be_saved_is_said_and_the_chores_go_on(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    def locked(*_a: Any, **_k: Any) -> None:
        raise PermissionError("locked")
    monkeypatch.setattr(chores.jsonio, "save", locked)
    g = chest_game()
    g.roles = {"bank": "none"}
    g.pages["none"] = [("Hero, welcome", None)]
    out = chores.run(as_bot(g), cfg(bank=True, contribution_chests=True, chest_count=1))
    assert [c for c, _n in out] == ["bank", "contribution_chests"] and g.chests == 1
    assert any("couldn't write down" in line for line in g.lines)


def test_nothing_to_do_is_spoken(world: type[Game]) -> None:
    g = world({}, {})
    spoken: list[str] = []
    g.log = lambda line, speak=False: spoken.append(line) if speak else None  # type: ignore[method-assign]
    chores.run(as_bot(g), cfg())
    assert spoken == ["no daily chores to do: turn some on in Tools, Daily chores"]


# ---------------------------------------------------------------------------------------- before farming
KEY = "Hero--S1--1"


def before_farming(monkeypatch: pytest.MonkeyPatch, chores_run: Callable[[], None]) -> tuple[Run, Any, Runner, list[str]]:
    """A plan's run about to do the chores first, with chores_run standing in for the chores."""
    said: list[str] = []

    def quiet(*_a: object) -> None:
        pass

    def log(line: str, speak: bool = False) -> None:
        said.append(line)
    bot = SimpleNamespace(p={"chores": {"before_farming": True, "bank": True}}, log=log)
    run = Run("farm map=5121\n", "Night", 1, quiet, quiet)
    run.kind, run.profile = "plan", KEY
    script = Runner(as_bot(bot), run.text)
    run.script = script

    def stood_in(b: Any, cfg: Any, check_only: bool = False, only: Any = None, start: bool = False,
                 refused: bool = False, drop_kept: bool = False) -> list[tuple[str, str]]:
        chores_run()
        return []
    monkeypatch.setattr(chores, "run", stand_in(chores.run, stood_in))
    monkeypatch.setattr(restarts, "hold", stand_in(restarts.hold, lambda b, job: said.append("held: " + job)))
    return run, bot, script, said


def test_a_death_during_the_chores_first_goes_on_with_them(monkeypatch: pytest.MonkeyPatch) -> None:
    tries: list[int] = []

    def die_once() -> None:
        tries.append(1)
        if len(tries) == 1:
            raise Respawned()
    run, bot, script, said = before_farming(monkeypatch, die_once)
    run._chores_first(as_bot(bot), script)  # pyright: ignore[reportPrivateUsage]
    assert len(tries) == 2 and "died during the day's chores - going on with them" in said


def test_dying_every_time_leaves_the_chores_and_the_run_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    tries: list[int] = []

    def die() -> None:
        tries.append(1)
        raise Respawned()
    run, bot, script, said = before_farming(monkeypatch, die)
    run._chores_first(as_bot(bot), script)  # pyright: ignore[reportPrivateUsage]
    assert len(tries) == CHORE_DEATHS and "leaving them for now" in said[-1]


def test_the_chores_first_wait_for_a_server_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    run, bot, script, said = before_farming(monkeypatch, lambda: said.append("ran"))
    run._chores_first(as_bot(bot), script)  # pyright: ignore[reportPrivateUsage]
    assert said.index("held: " + activities.get("chores").label) < said.index("ran")


def test_a_game_lost_during_the_chores_first_does_not_bring_the_before_list_back(
        monkeypatch: pytest.MonkeyPatch) -> None:
    def lost() -> None:
        raise GameLost("gone")
    run, bot, script, _said = before_farming(monkeypatch, lost)
    with pytest.raises(GameLost):
        run._chores_first(as_bot(bot), script)  # pyright: ignore[reportPrivateUsage]
    row = resume.get(KEY)
    assert row is not None and row["before_done"] is True and row["path"] == []


def test_a_run_carried_on_keeps_its_place_through_the_chores(monkeypatch: pytest.MonkeyPatch) -> None:
    run, bot, script, _said = before_farming(monkeypatch, lambda: None)
    run.resume_row = {"item": "plan:Night", "path": [{"i": 0}], "vars": {"n": 2}, "minutes": 9.0, "kills": 4,
                      "before_done": False}
    run._chores_first(as_bot(bot), script)  # pyright: ignore[reportPrivateUsage]
    row = resume.get(KEY)
    assert row is not None and row["path"] == [{"i": 0}] and row["kills"] == 4 and row["before_done"] is True


# ---------------------------------------------------------------------------------------- the window
def test_the_window_greys_what_is_off_and_takes_you_to_the_pet(monkeypatch: pytest.MonkeyPatch) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import chores as gui
    app = wx.GetApp() or wx.App(False)
    assert app is not None
    frame = wx.Frame(None)
    d = gui.ChoresDialog(frame, "Hero")
    try:
        off = (d.pet, d.stop_at, d.build_first, d.build_highlands, d.build_taken, d.build_cannon, d.build_supply,
               d.build_posts)
        assert not any(c.IsThisEnabled() for c in off)
        d.rebirth.SetSelection(1)
        d.construction.SetSelection(2)
        d.sync_chores()
        assert all(c.IsThisEnabled() for c in off)
        d.build_highlands.SetValue(False)
        d.sync_chores()
        assert not d.build_taken.IsThisEnabled()
        d.pet.SetValue("")
        shown: list[object] = []
        monkeypatch.setattr(gui.wx, "MessageBox", returning(wx.OK))
        monkeypatch.setattr(gui, "show_control", shown.append)
        d.done(wx.ID_OK)
        assert shown == [d.pet]
    finally:
        d.Destroy()
        frame.Destroy()
