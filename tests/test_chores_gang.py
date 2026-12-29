"""The gang chores (engine/chores.py): donation, construction and the Animal Shed are written down only
on the game's answer, a menu that doesn't come is asked for 3 times in all, a highland that won't open
doesn't stop the others, and a highland is left by its Teleportation circle."""

from __future__ import annotations

from typing import Any, cast

import pytest
from conftest import as_bot, stand_in

import test_chores
from test_chores import (EAST, HIGHLAND, TURRET, WALL, WEST, Action, Entry, Game, Pages, cfg, highland_game,
                         site_pages, world as world)  # noqa: F401
from test_gathering_review import CircleBot
from unclefarmer import travel
from unclefarmer.engine import chores

DONATE = {"10000": "donate 10000 Arnebia", "20000": "donate 20000 Arnebia", "diamonds": "donate 20 diamonds"}
NO_BUILDS = {"build_cannon": False, "build_supply": False, "build_posts": False}


def says(*lines: str) -> Action:
    def act(g: Game) -> None:
        for line in lines:
            g.say(line)
    return act


def head(kind: str, answer: Action | None = None, lost: int = 0, listed: bool = True) -> Pages:
    """The Head of the inner hall as the game shows it: Donation, the amounts, "are you sure?".
    answer: what Confirm does; lost: so many times the question doesn't come."""
    pressed: list[int] = []

    def amount(_g: Game) -> str | None:
        pressed.append(1)
        return None if len(pressed) <= lost else "sure"
    amounts: list[Entry] = [("%s, can get 5000 gang Contributions" % DONATE[kind], amount)] if listed else []
    amounts.append(("Note: Each member can only donate once a day", None))
    return {"Head of inner hall": [("take Mission", None), ("Donation", "amounts")],
            "amounts": amounts,
            "sure": [("Are you sure you want to donate?", None), ("Confirm", answer), ("cancel", None)]}


def pressed(g: Game, kind: str) -> int:
    return sum(1 for text in g.chosen if text.startswith(DONATE[kind]))


def donated(g: Game, kind: str) -> list[tuple[str, str]]:
    return chores.run(as_bot(g), cfg(donation=kind))


# ---------------------------------------------------------------------------------------- donation
def test_a_diamond_donation_without_an_answer_is_not_written_down(world: type[Game]) -> None:
    g = world(head("diamonds"), {"gang_entrance": "gate"})
    out = donated(g, "diamonds")
    assert out[0][1] == "the donation couldn't be confirmed: no answer from the game"
    assert "donation" not in chores.done_today("Hero")
    assert pressed(g, "diamonds") == 1 and g.chosen.count("Confirm") == 1     # confirmed: never a second press


@pytest.mark.parametrize("kind", ["diamonds", "10000"])
def test_the_game_s_thanks_write_a_donation_down(world: type[Game], kind: str) -> None:
    g = world(head(kind, says("Thank you for your donation")), {"gang_entrance": "gate"})
    out = donated(g, kind)                                 # (the bag not seen to move yet, for the arnebia one)
    assert out[0][1].startswith("done:") and "donation" in chores.done_today("Hero")


def test_the_arnebia_leaving_the_bag_writes_a_donation_down(world: type[Game]) -> None:
    def take(g: Game) -> None:
        g.arnebia -= 20000
    g = world(head("20000", take), {"gang_entrance": "gate"})
    assert donated(g, "20000")[0][1].startswith("done:") and "donation" in chores.done_today("Hero")


def test_an_unread_bag_is_never_the_proof_of_a_donation(world: type[Game]) -> None:
    g = world(head("20000"), {"gang_entrance": "gate"})

    def unread(h: Game) -> None:
        h.bag_unread = True  # type: ignore[attr-defined]
        h.bag_rows = lambda: []  # type: ignore[method-assign]
    g.pages["sure"] = [("Confirm", unread)]
    out = donated(g, "20000")
    assert "couldn't be confirmed" in out[0][1] and "donation" not in chores.done_today("Hero")


def test_a_refused_donation_says_why_and_stays_due(world: type[Game]) -> None:
    g = world(head("diamonds", says("You don't have enough diamonds")), {"gang_entrance": "gate"})
    out = donated(g, "diamonds")
    assert out[0][1] == "the donation couldn't be confirmed: You don't have enough diamonds"
    assert "donation" not in chores.done_today("Hero") and pressed(g, "diamonds") == 1


@pytest.mark.parametrize("lost,done", [(2, True), (99, False)])
def test_a_donation_question_that_does_not_come_is_asked_3_times_in_all(world: type[Game], lost: int,
                                                                        done: bool) -> None:
    g = world(head("diamonds", says("Thank you for your donation"), lost=lost), {"gang_entrance": "gate"})
    donated(g, "diamonds")
    assert pressed(g, "diamonds") == 3 and g.chosen.count("Confirm") == int(done)
    assert ("donation" in chores.done_today("Hero")) is done


def test_a_list_without_the_chosen_amount_says_nothing_of_today(world: type[Game]) -> None:
    g = world(head("20000", listed=False), {"gang_entrance": "gate"})
    out = donated(g, "20000")
    assert out[0][1] == "the chosen donation isn't offered now" and "donation" not in chores.done_today("Hero")


def test_stop_at_the_donation_leaves_it_to_the_next_run(world: type[Game]) -> None:
    def stop(h: Game) -> None:
        h.stop_event.set()
        raise chores.Stopped("stopped by you", final=True)
    g = world(head("diamonds", stop), {"gang_entrance": "gate"})
    with pytest.raises(chores.Stopped):
        donated(g, "diamonds")
    assert chores.done_today("Hero") == {}
    g.stop_event.clear()
    g.pages.update(head("diamonds", says("already donated today")))      # it had gone through
    assert donated(g, "diamonds")[0][1] == "already donated today" and "donation" in chores.done_today("Hero")


def test_check_only_says_when_the_reserve_would_stop_the_donation(world: type[Game]) -> None:
    g = world(head("20000"), {"gang_entrance": "gate"}, arnebia=25000)        # reserve 20000: 5000 spare
    out = chores.run(as_bot(g), cfg(donation="20000"), check_only=True)
    assert out[0][1] == "not enough arnebia above your reserve for a 20000 arnebia donation"
    assert pressed(g, "20000") == 0


# ---------------------------------------------------------------------------------------- Animal Shed
BEAST = "Breeding King beetle; 85.0% complete"


def shed(answers: list[Action | None], lost: int = 0) -> Pages:
    """The Animal Shed: press to feed, then "are you sure?" (not for the first `lost` presses).
    answers: what each Confirm does, the last one again for any after it."""
    presses: list[int] = []
    confirms: list[int] = []

    def press(_g: Game) -> str | None:
        presses.append(1)
        return None if len(presses) <= lost else "sure"

    def confirm(g: Game) -> None:
        answer = answers[min(len(confirms), len(answers) - 1)]
        confirms.append(1)
        if answer is not None:
            answer(g)
    return {"Animal Shed": [("%s; press to feed" % BEAST, press), ("Administration", None)],
            "sure": [("each feed pays. Are you sure you want to feed?", None), ("Confirm", confirm), ("cancel", None)]}


def fed(g: Game) -> list[tuple[str, str]]:
    return chores.run(as_bot(g), cfg(feed=True))


def pays_2000(g: Game) -> None:
    g.arnebia += 2000


def test_a_feed_with_nothing_to_see_is_asked_again(world: type[Game]) -> None:
    g = world(shed([None, says("You have fed today")]), {"gang_entrance": "gate"})
    out = fed(g)
    assert out == [("feed", "fed " + BEAST)] and "feed" in chores.done_today("Hero")
    assert g.talked.count("Animal Shed") == 2


def test_a_feed_that_is_never_answered_stays_due_with_what_the_game_said(world: type[Game]) -> None:
    g = world(shed([says("Your gang rank is too low")]), {"gang_entrance": "gate"})
    out = fed(g)
    assert out[0][1] == "the feeding of %s couldn't be confirmed: Your gang rank is too low" % BEAST
    assert "feed" not in chores.done_today("Hero") and g.chosen.count("Confirm") == 3


def test_a_feed_question_that_never_comes_stays_due(world: type[Game]) -> None:
    g = world(shed([pays_2000], lost=99), {"gang_entrance": "gate"})
    out = fed(g)
    assert "couldn't be confirmed" in out[0][1] and "feed" not in chores.done_today("Hero")
    assert g.chosen.count("%s; press to feed" % BEAST) == 3 and "Confirm" not in g.chosen


def test_a_feed_question_that_comes_at_the_third_ask_is_confirmed(world: type[Game]) -> None:
    g = world(shed([pays_2000], lost=2), {"gang_entrance": "gate"}, arnebia=0)
    assert fed(g) == [("feed", "fed " + BEAST)] and g.arnebia == 2000 and g.chosen.count("Confirm") == 1


def test_a_line_about_something_else_leaves_a_rewarded_feed_fed(world: type[Game]) -> None:
    def busy(g: Game) -> None:
        g.say("the arena is not open today")
        pays_2000(g)
    g = world(shed([busy]), {"gang_entrance": "gate"})
    assert fed(g) == [("feed", "fed " + BEAST)] and "feed" in chores.done_today("Hero")


def test_a_feed_made_by_hand_is_said_so(world: type[Game]) -> None:
    g = world(shed([says("You have fed today")]), {"gang_entrance": "gate"})
    assert fed(g) == [("feed", "already fed today")] and "feed" in chores.done_today("Hero")


# ---------------------------------------------------------------------------------------- construction
def posts_only(**over: Any) -> dict[str, Any]:
    return cfg(**{"construction": 2, "build_highlands": False, **over})


def test_a_place_that_offers_nothing_to_build_leaves_construction_due(world: type[Game]) -> None:
    pages: Pages = {WEST: [(WEST, None)], EAST: [(EAST, None)]}
    g = world(pages, {"gang_entrance": "gate"})
    out = chores.run(as_bot(g), posts_only())
    assert "it offers nothing to build or repair" in out[0][1] and "construction" not in chores.done_today("Hero")


def test_a_refusal_in_unknown_words_is_told_and_leaves_construction_due(world: type[Game]) -> None:
    pages, _builds = site_pages({WEST: 1})
    pages[WEST] = [(WEST, None), ("each time can get 1gang contributions; 1gang points; 6000 Arnebia", None),
                   ("build", says("Your gang rank is too low"))]
    g = world(pages, {"gang_entrance": "gate"})
    out = chores.run(as_bot(g), posts_only(construction=1))
    assert "Your gang rank is too low" in out[0][1] and "construction" not in chores.done_today("Hero")


def lose_first(g: Game, page: str, lost: int) -> list[int]:
    """The first `lost` presses of "build" at `page` do nothing."""
    presses: list[int] = []
    rows = cast("list[Entry]", g.pages[page])

    def patched(action: Any) -> Action:
        def act(h: Game) -> str | None:
            presses.append(1)
            return None if len(presses) <= lost else action(h)
        return act
    g.pages[page] = [(text, patched(nxt)) if text == "build" else (text, nxt) for text, nxt in rows]
    return presses


def test_a_lost_build_that_pays_nothing_is_pressed_again(world: type[Game]) -> None:
    pages, builds = site_pages({WEST: 1}, pays=0)
    g = world(pages, {"gang_entrance": "gate"})
    presses = lose_first(g, WEST, 1)
    out = chores.run(as_bot(g), posts_only(construction=1))
    assert builds == {WEST: 1} and len(presses) == 3 and out[0][1] == "builds made: 1"
    assert chores.made_today("Hero", "construction").n == 1


def test_a_build_nothing_ever_confirms_is_not_counted(world: type[Game]) -> None:
    pages, _builds = site_pages({WEST: 1}, pays=0)
    g = world(pages, {"gang_entrance": "gate"})
    presses = lose_first(g, WEST, 99)
    out = chores.run(as_bot(g), posts_only(construction=1))
    assert len(presses) == 3 and "the build at the %s couldn't be confirmed" % WEST in out[0][1]
    assert chores.made_today("Hero", "construction").n == 0 and "construction" not in chores.done_today("Hero")


def test_another_member_s_build_is_never_taken_for_ours(world: type[Game]) -> None:
    pages, _builds = site_pages({WEST: 1}, pays=0)
    percent = [40]
    rows = cast("list[Entry]", pages[WEST])

    def page(_g: Game) -> list[Entry]:
        percent[0] += 1                              # others build between our asks; our press is lost
        return [("the completeness is %d%%" % percent[0], None),
                *((text, None) if text == "build" else (text, nxt) for text, nxt in rows)]
    pages[WEST] = page
    g = world(pages, {"gang_entrance": "gate"})
    out = chores.run(as_bot(g), posts_only(construction=1))
    assert "couldn't be confirmed" in out[0][1] and g.chosen.count("build") == 3
    assert chores.made_today("Hero", "construction").n == 0 and "construction" not in chores.done_today("Hero")


def test_stop_while_a_build_is_asked_about_counts_it(world: type[Game]) -> None:
    pages, _builds = site_pages({WEST: 1}, pays=0)
    g = world(pages, {"gang_entrance": "gate"})
    talk = g.talk

    def stop_on_the_second(name: str, at: Any = None, stand: Any = None) -> bool:
        if name in g.talked:
            g.stop_event.set()
            raise chores.Stopped("stopped by you", final=True)
        return talk(name, at, stand)
    g.talk = stop_on_the_second  # type: ignore[method-assign]
    with pytest.raises(chores.Stopped):
        chores.run(as_bot(g), posts_only(construction=1))
    assert chores.made_today("Hero", "construction").n == 1        # never more than set


def test_a_repair_that_pays_nothing_is_proved_by_the_menu(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(test_chores, "REPAIR_PAY", "Each time of repair can get 1gang contributions; "
                                                   "1gang points; 0 Arnebia")
    g, repairs = highland_game(world)
    out = chores.run(as_bot(g), cfg(construction=2))
    assert repairs == [(38, TURRET), (38, WALL)] and out[0][1] == "builds made: 2"
    assert g.chosen.count("repair") == 2                           # "you've repaired it today": no second press


def shut(g: Game, number: int) -> None:
    """The game doesn't take us into highland number."""
    rows = cast("list[Entry]", g.pages["occupied"])
    g.pages["occupied"] = [(t, None) if t.endswith(" %d" % number) else (t, n) for t, n in rows]


def entries(g: Game, number: int) -> int:
    return sum(1 for text in g.chosen if text.endswith("Highland %d" % number))


def test_a_highland_that_will_not_open_does_not_stop_the_others(world: type[Game]) -> None:
    g, repairs = highland_game(world, {38: {TURRET: 90.0, WALL: 90.0}, 41: {TURRET: 50.0, WALL: 60.0}})
    shut(g, 38)
    out = chores.run(as_bot(g), cfg(construction=2, **NO_BUILDS))
    assert repairs == [(41, TURRET), (41, WALL)] and out[0][1] == "builds made: 2"
    assert entries(g, 38) == 1


def test_a_shut_highland_is_told_and_leaves_construction_due(world: type[Game]) -> None:
    g, repairs = highland_game(world, {38: {TURRET: 90.0, WALL: 90.0}})
    shut(g, 38)
    out = chores.run(as_bot(g), cfg(construction=2, **NO_BUILDS))
    assert repairs == [] and out[0][1] == "builds made: 0; couldn't get into highland 38"
    assert "construction" not in chores.done_today("Hero") and entries(g, 38) == 1     # not again at 100%


STILL = "still in the highland: its Teleportation circle leads back to the gang's main mansion"


def test_stop_in_a_highland_says_we_are_still_in_it(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    g, _repairs = highland_game(world)

    def stop(*_a: Any, **_k: Any) -> None:
        g.stop_event.set()
        raise chores.Stopped("stopped by you", final=True)
    monkeypatch.setattr(chores, "_try_places", stand_in(chores._try_places, stop))  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(chores.Stopped):
        chores.run(as_bot(g), cfg(construction=2))
    assert g.mid == HIGHLAND and STILL in g.lines and "Return to Main mansion" not in g.chosen


def test_stop_while_going_into_a_highland_says_it_too(world: type[Game]) -> None:
    g, _repairs = highland_game(world)

    def stopped(mid: int, seconds: float) -> bool:
        g.stop_event.set()
        raise chores.Stopped("stopped by you", final=True)
    g.wait_map_change = stopped  # type: ignore[method-assign]
    with pytest.raises(chores.Stopped):
        chores.run(as_bot(g), cfg(construction=2))
    assert STILL in g.lines


def test_check_only_names_a_place_not_used_today(world: type[Game]) -> None:
    pages, builds = site_pages({WEST: 1, EAST: 1})
    g = world(pages, {"gang_entrance": "gate"})
    chores.run(as_bot(g), posts_only(construction=1))
    out = chores.run(as_bot(g), posts_only(), check_only=True)
    assert out[0][1] == "can build at the " + EAST and builds == {WEST: 1}


# ---------------------------------------------------------------------------------------- travel
def test_a_highland_is_left_by_its_circle() -> None:
    b = CircleBot()
    b._map = travel.HIGHLAND_MAP  # pyright: ignore[reportPrivateUsage]
    assert b.leave_instance() is True and b.map_id() == 4001 and b.keys == []


def test_a_highland_without_its_circle_is_left_the_old_way() -> None:
    b = CircleBot(circle=False)
    b._map = travel.HIGHLAND_MAP  # pyright: ignore[reportPrivateUsage]
    b._open_own_chest = lambda mid: False  # type: ignore[method-assign]
    assert b.leave_instance() is False and b.keys == ["lctrl+enter"]      # the Action menu, as before
