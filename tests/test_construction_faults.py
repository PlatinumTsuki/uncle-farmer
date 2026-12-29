"""The Construction scanner when the game is slow or something goes wrong halfway: a menu that doesn't
come or comes late, a death inside a highland, a run stopped in there, and which announcements are
taken for our own old reports."""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any, cast

import pytest
from conftest import as_bot, stand_in

from test_chores import HIGHLAND, INNER, TURRET, WALL, Entry, Game as World, highland_game, world as world  # noqa: F401
from test_construction_scan import (ELDER, ROWS, Game, auto_game, both, keep, typed as typed)  # noqa: F401
from unclefarmer.engine import chores, constructionscan as hr, turretfire
from unclefarmer.engine.botparts.base import Respawned, Stopped

NO_RIGHTS = [["Action menu"], ["Disorder gang", "quit"]]


# ---------------------------------------------------------------- the list of highlands
def slow_list(g: World, lost: int, page: str = "occupied", entry: str = "Highland Entrance") -> list[int]:
    """The entry that opens `page` answers with nothing the first `lost` times."""
    asked: list[int] = []
    menu = cast("list[Entry]", g.pages[entry])

    def open_list(_g: World) -> str | None:
        asked.append(1)
        return None if len(asked) <= lost else page
    g.pages[entry] = [(text, open_list if nxt == page else nxt) for text, nxt in menu]
    return asked


def test_a_list_that_comes_at_the_third_ask_is_read(world: type[World]) -> None:
    g, _repairs = highland_game(world)
    asked = slow_list(g, 2)
    assert chores.next_highland(as_bot(g), set()) == 38
    assert len(asked) == 3 and g.talked.count("Highland Entrance") == 3


@pytest.mark.parametrize("call", ["next", "enter", "held"])
def test_a_list_that_never_comes_is_an_error_not_an_empty_list(world: type[World], call: str) -> None:
    g, _repairs = highland_game(world)
    asked = slow_list(g, 99)
    with pytest.raises(chores.Stopped, match="list of highlands didn't come"):
        if call == "next":
            chores.next_highland(as_bot(g), set())
        elif call == "enter":
            chores.enter_highland(as_bot(g), 38)
        else:
            chores.read_held(as_bot(g))
    assert len(asked) == chores.LIST_ASKS == 3 and not chores.held_complete(as_bot(g))


def test_a_gang_with_no_highland_still_has_none(world: type[World]) -> None:
    g, _repairs = highland_game(world, {})
    assert chores.next_highland(as_bot(g), set()) is None
    assert chores.read_held(as_bot(g)) == set() and chores.held_complete(as_bot(g))
    assert g.talked.count("Highland Entrance") == 2


def two_pages(g: World, lost: int) -> list[int]:
    pages = g.pages["occupied"]
    assert isinstance(pages, list)
    g.pages["occupied"] = [pages[0], ("next page: 2", "more")]
    g.pages["more"] = [pages[1]]
    return slow_list(g, lost, "more", "occupied")


def test_a_second_page_that_comes_late_is_still_read(world: type[World]) -> None:
    g, _repairs = highland_game(world, {38: {TURRET: 90.0, WALL: 90.0}, 41: {TURRET: 90.0, WALL: 90.0}})
    two_pages(g, 1)
    assert chores.read_held(as_bot(g)) == {38, 41} and chores.held_complete(as_bot(g))


def test_a_second_page_that_never_comes_is_not_the_end_of_the_list(world: type[World]) -> None:
    g, _repairs = highland_game(world, {38: {TURRET: 90.0, WALL: 90.0}, 41: {TURRET: 90.0, WALL: 90.0}})
    two_pages(g, 99)
    with pytest.raises(chores.Stopped, match="didn't come"):
        chores.next_highland(as_bot(g), {38})
    with pytest.raises(chores.Stopped, match="didn't come"):
        chores.read_held(as_bot(g))
    assert not chores.held_complete(as_bot(g))


def test_a_scan_without_the_list_keeps_the_old_report(typed: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    keep(ROWS)
    before = hr.load()
    g, _logged = auto_game(monkeypatch, 100.0)

    def gone(*_a: Any, **_k: Any) -> int | None:
        raise chores.Stopped("the list of highlands didn't come")
    monkeypatch.setattr(chores, "next_highland", stand_in(chores.next_highland, gone))
    with pytest.raises(chores.Stopped, match="didn't come"):
        hr.scan(as_bot(g), False)
    assert hr.load() == before


# ---------------------------------------------------------------- inside a highland
@pytest.mark.parametrize("error,left", [(Respawned, 0), (chores.Stopped, 1), (ValueError, 1), (None, 1)])
def test_a_highland_is_left_however_it_ends_except_by_dying(monkeypatch: pytest.MonkeyPatch,
                                                            error: type[Exception] | None, left: int) -> None:
    went: list[int] = []
    monkeypatch.setattr(chores, "leave_highland", stand_in(chores.leave_highland, lambda b: went.append(1)))
    bot = SimpleNamespace(stop_event=threading.Event(), map_id=lambda: HIGHLAND)        # no Stop pressed

    def inside() -> None:
        with chores.leaving_highland(as_bot(bot)):
            if error is not None:
                raise error("x")
    if error is None:
        inside()
    else:
        with pytest.raises(error):
            inside()
    assert len(went) == left


def _inside(b: Any, raised: BaseException) -> None:
    with chores.leaving_highland(as_bot(b)):
        raise raised


def _said(text: str, **marks: Any) -> Stopped:
    e = Stopped(text)
    for key, value in marks.items():
        setattr(e, key, value)
    return e


@pytest.mark.parametrize("moved_to", [1041, 3001])
def test_a_request_obeyed_in_a_highland_is_not_replaced_by_the_way_back(monkeypatch: pytest.MonkeyPatch,
                                                                        moved_to: int) -> None:
    """ "come" or "home" inside a highland: we are elsewhere when the run ends, so nothing is pressed."""
    monkeypatch.setattr(chores, "leave_highland", stand_in(chores.leave_highland, lambda b: pytest.fail("walked")))
    bot = SimpleNamespace(stop_event=threading.Event(), map_id=lambda: moved_to)
    call = _said("went to Bob as they asked", final=True, friend="Bob", stay=True)
    with pytest.raises(Stopped) as got:
        _inside(bot, call)
    assert got.value is call


def test_a_come_beside_a_player_in_the_highland_stays_there(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import follow
    monkeypatch.setattr(follow, "next_to", stand_in(follow.next_to, lambda bot, name: name == "Bob"))
    monkeypatch.setattr(chores, "leave_highland", stand_in(chores.leave_highland, lambda b: pytest.fail("walked")))
    bot = SimpleNamespace(stop_event=threading.Event(), map_id=lambda: HIGHLAND)
    with pytest.raises(Stopped, match="Bob"):
        _inside(bot, _said("went to Bob as they asked", final=True, friend="Bob"))


@pytest.mark.parametrize("why", [_said("lost", final=True), ValueError("bug"), _said("menu missing")])
def test_a_way_out_that_fails_never_replaces_what_is_on_its_way(monkeypatch: pytest.MonkeyPatch,
                                                                why: BaseException) -> None:
    def stuck(b: Any) -> None:
        raise chores.Stopped("couldn't get back from the highland")
    monkeypatch.setattr(chores, "leave_highland", stand_in(chores.leave_highland, stuck))
    bot = SimpleNamespace(stop_event=threading.Event(), map_id=lambda: HIGHLAND)
    with pytest.raises(type(why)) as got:
        _inside(bot, why)
    assert got.value is why


@pytest.mark.parametrize("met,final,wins", [
    ("death", False, "death"), ("death", True, "first"),        # dying on the way out, unless the run ends
    ("lost", False, "lost"), ("lost", True, "first")])          # the game lost on the way out
def test_a_death_or_the_runs_end_met_on_the_way_out(monkeypatch: pytest.MonkeyPatch, met: str, final: bool,
                                                    wins: str) -> None:
    later: BaseException = Respawned() if met == "death" else _said("the game is gone", final=True)

    def out(b: Any) -> None:
        raise later
    monkeypatch.setattr(chores, "leave_highland", stand_in(chores.leave_highland, out))
    bot = SimpleNamespace(stop_event=threading.Event(), map_id=lambda: HIGHLAND)
    first = _said("first", final=final)
    with pytest.raises(BaseException) as got:
        _inside(bot, first)
    assert got.value is (first if wins == "first" else later)


@pytest.mark.parametrize("who", ["scan", "repairs", "firing"])
def test_a_death_in_a_highland_reaches_whoever_starts_over(world: type[World], monkeypatch: pytest.MonkeyPatch,
                                                           who: str) -> None:
    g, _repairs = highland_game(world)

    def die(*_a: Any, **_k: Any) -> Any:
        raise Respawned()
    monkeypatch.setattr(chores, "leave_highland", stand_in(chores.leave_highland, lambda b: pytest.fail("left")))
    with pytest.raises(Respawned):
        if who == "scan":
            monkeypatch.setattr(hr, "_read_place", stand_in(hr._read_place, die))  # pyright: ignore[reportPrivateUsage]
            hr._read_highlands(as_bot(g), False)  # pyright: ignore[reportPrivateUsage]
        elif who == "repairs":
            monkeypatch.setattr(chores, "_try_places", die)
            chores.run(as_bot(g), {**chores.DEFAULTS, "bank": False, "bounty": False, "construction": 2})
        else:
            day = turretfire.Day()
            monkeypatch.setattr(day, "fire", die)
            turretfire._visit(as_bot(g), turretfire.settings_of(chores.DEFAULTS), 38, False, day)  # pyright: ignore[reportPrivateUsage]


def test_a_run_stopped_in_a_highland_leaves_it_by_its_circle_first(world: type[World]) -> None:
    g, _repairs = highland_game(world)
    assert chores.next_highland(as_bot(g), set()) == 38 and g.mid == HIGHLAND
    chores.inner_hall(as_bot(g))
    assert g.mid == INNER and g.chosen[-1] == "Return to Main mansion"


def test_a_circle_that_does_not_answer_still_leaves_the_ordinary_way(world: type[World],
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    g, _repairs = highland_game(world)
    g.mid = HIGHLAND
    tried: list[int] = []

    def stuck(b: Any) -> None:
        tried.append(1)
        raise chores.Stopped("couldn't get back from the highland")
    monkeypatch.setattr(chores, "leave_highland", stand_in(chores.leave_highland, stuck))
    chores.inner_hall(as_bot(g))
    assert tried == [1]
    g.stop_event.set()                                  # the player's Stop is never swallowed
    with pytest.raises(chores.Stopped):
        chores.inner_hall(as_bot(g))


# ---------------------------------------------------------------- a late answer of the other camp
CANNON, SUPPLY = "Level 5 Magic Cannon Construction", "Level 5 Supply Camp Construction"


def camp_answers(answers: list[str]) -> tuple[Game, list[str]]:
    g = Game()
    asked: list[str] = []

    def talk(name: str, at: Any = None, stand: Any = None) -> bool:
        asked.append(name)
        g.menu = [[answers.pop(0)], ["build"]]
        return True
    g.talk = talk  # type: ignore[method-assign]
    return g, asked


def test_the_other_camps_late_menu_is_closed_and_this_camp_asked_again() -> None:
    g, asked = camp_answers(["Level 5 Magic Cannon Construction; Completed 62.0%",
                             "Level 5 supply camp construction; Completed 40.0%"])
    assert hr._read_place(as_bot(g), SUPPLY) == 40.0 and asked == [SUPPLY] * 2  # pyright: ignore[reportPrivateUsage]
    assert g.chosen == [] and g.menu is None


def test_a_camp_only_ever_answered_for_the_other_couldnt_be_read() -> None:
    g, asked = camp_answers(["Level 5 Supply Camp Construction; Completed 40.0%"] * 3)
    assert hr._read_place(as_bot(g), CANNON) is None and len(asked) == 3  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize("name,text", [(CANNON, "the completeness is 12.0%"), (TURRET, "the completeness is 12.0%"),
                                       (SUPPLY, "Supply Camp beside the Magic Cannon; Completed 12.0%")])
def test_a_menu_that_names_no_other_camp_is_taken_at_once(name: str, text: str) -> None:
    g, asked = camp_answers([text])
    assert hr._read_place(as_bot(g), name) == 12.0 and len(asked) == 1  # pyright: ignore[reportPrivateUsage]


# ---------------------------------------------------------------- an Action menu that doesn't come
def slow_action(g: Game, lost: int) -> list[str]:
    pressed: list[str] = []
    real = g.key

    def key(k: str) -> None:
        if k != "backspace":
            pressed.append(k)
            if len(pressed) <= lost:
                return
        real(k)
    g.key = key  # type: ignore[method-assign]
    return pressed


def quiet_game(action: list[list[str]] | None = None) -> tuple[Game, list[str]]:
    keep(ROWS)
    g = Game(action)
    logged: list[str] = []
    g.log = lambda line, speak=False: logged.append(line)  # type: ignore[attr-defined]
    g.said = ["sent"]
    g.chat = both(hr.message({"rows": ROWS}))
    return g, logged


def test_an_action_menu_that_comes_at_the_third_ask_publishes(typed: list[str]) -> None:
    g, _logged = quiet_game()
    pressed = slow_action(g, 2)
    hr.publish(as_bot(g), "broadcast")
    assert len(pressed) == 3 and typed == [hr.message({"rows": ROWS})]


def test_an_action_menu_that_never_comes_is_said_as_such(typed: list[str]) -> None:
    g, _logged = quiet_game()
    pressed = slow_action(g, 99)
    with pytest.raises(chores.Stopped, match="Action menu didn't open") as stopped:
        hr.publish(as_bot(g), "broadcast")
    assert len(pressed) == 3 and typed == [] and not stopped.value.final


def test_a_menu_without_the_entry_is_not_asked_again(typed: list[str]) -> None:
    g, _logged = quiet_game(NO_RIGHTS)
    pressed = slow_action(g, 0)
    with pytest.raises(chores.Stopped, match="elder"):
        hr.publish(as_bot(g), "broadcast")
    assert len(pressed) == 1


def test_a_schedule_without_an_action_menu_does_not_blame_the_rights(typed: list[str],
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    g, logged = auto_game(monkeypatch, 50.0, ELDER)
    slow_action(g, 99)
    with pytest.raises(chores.Stopped, match="didn't open"):
        hr.scan_and_publish(as_bot(g), "system")
    hr.scan_and_publish(as_bot(g), "system", need_rights=False)      # the window's publish still scans
    assert typed == [] and "didn't open" in logged[-1] and "rights" not in logged[-1] and hr.load() is not None


# ---------------------------------------------------------------- which announcements are our old reports
def listed(*titles: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for i, title in enumerate(titles):
        rows += [[title], ["Hero issued at Nov %02d, 10:00:00, 2026" % (20 - i), "delete"]]
    return rows


def announce(notices: list[list[str]]) -> Game:
    g, _logged = quiet_game()
    g.notices = notices
    hr.publish(as_bot(g), "announcement")
    return g


@pytest.mark.parametrize("title", [
    "1;New; %s: highland 38.." % hr.TITLE, "2;%s; highla..; Press to see the full text" % hr.HIGHLANDS_TITLE,
    "3;Highland components most damaged to least: 38..", "4;%s" % hr.ALL_FINE, "5;New; %s.." % hr.ALL_FINE,
    "6;%s; Press to see the full text" % hr.ALL_FINE])
def test_each_report_of_ours_is_recognised(typed: list[str], title: str) -> None:
    g = announce(listed("1;New; %s: highland 38.." % hr.TITLE, title))
    assert g.deleted == ["Hero issued at Nov 19, 10:00:00, 2026"]


@pytest.mark.parametrize("title", [
    "2;Please check %s tonight" % hr.TITLE, "2;New; read Highland components most damaged to least",
    "2;%s Well done!" % hr.ALL_FINE, "2;All scanned constructions are at 100% of nothing"])
def test_an_announcement_written_by_hand_is_left(typed: list[str], title: str) -> None:
    g = announce(listed("1;New; %s: highland 38.." % hr.TITLE, title))
    assert g.deleted == []


def test_a_new_all_at_100_announcement_replaces_the_damage_report(typed: list[str]) -> None:
    keep([["highland 38 wall", 100.0]])
    g = Game()
    g.log = lambda line, speak=False: None  # type: ignore[attr-defined]
    g.said = ["sent"]
    g.notices = listed("1;New; %s" % hr.ALL_FINE, "2;%s: highland 38.." % hr.TITLE)
    hr.publish(as_bot(g), "announcement")
    assert typed == [hr.ALL_FINE] and g.deleted == ["Hero issued at Nov 19, 10:00:00, 2026"]


def test_a_removal_the_game_does_not_make_is_not_counted(typed: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    g, logged = quiet_game()
    g.notices = listed("1;%s: a" % hr.TITLE, "2;%s: b" % hr.TITLE)
    monkeypatch.setattr(chores, "confirm", stand_in(chores.confirm, lambda b: None))
    real = g._act  # pyright: ignore[reportPrivateUsage]

    def refused(text: str, r: int) -> dict[str, Any]:
        if text != "delete":
            return real(text, r)
        g.deleted.append(text)
        g.menu = None
        return {"text": text}
    g._act = refused  # type: ignore[method-assign]
    hr.publish(as_bot(g), "announcement")
    assert len(g.deleted) == 1 and logged[-1] == "construction report published"


def test_removals_stop_at_the_most_and_are_all_counted(typed: list[str]) -> None:
    g, logged = quiet_game()
    g.notices = listed(*["%d;%s: x" % (i, hr.TITLE) for i in range(9)])
    hr.publish(as_bot(g), "announcement")
    assert len(g.deleted) == hr.OLD_REPORTS_MOST and "5 older reports" in logged[-1]


# ---------------------------------------------------------------- Copy says so
@pytest.mark.parametrize("copies", [True, False])
def test_copy_says_copied_only_when_it_did(monkeypatch: pytest.MonkeyPatch, copies: bool) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import chores as gui
    _app = wx.GetApp() or wx.App(False)
    monkeypatch.setattr(gui.constructionscan, "load", stand_in(hr.load, lambda: {"by": "Hero", "rows": ROWS}))
    monkeypatch.setattr(gui, "copy_text", stand_in(gui.copy_text, lambda text: copies))
    spoken: list[str] = []
    boxes: list[str] = []
    monkeypatch.setattr(gui.speech, "speak", stand_in(gui.speech.speak, lambda text: spoken.append(text) or True))
    def box(message: str, *_a: object) -> None:
        boxes.append(message)
    monkeypatch.setattr(gui.wx, "MessageBox", box)
    parent = wx.Frame(None)
    try:
        d = gui.ConstructionScanDialog(parent, True, "Hero")
        d.on_copy(wx.CommandEvent())
        d.Destroy()
    finally:
        parent.Destroy()
    assert spoken == (["Copied"] if copies else []) and len(boxes) == (0 if copies else 1)


# ---------------------------------------------------------------- the shared file
def test_noting_a_send_keeps_the_scan_another_game_saved_meanwhile(typed: list[str],
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    g, _logged = quiet_game()
    newer = {"at": "2026-12-20 10:00", "by": "Bob", "rows": [["highland 9 wall", 5.0]],
             "sent": {"Bob|system": "old"}}

    def type_text(b: Any, text: str) -> bool:
        hr.jsonio.save(hr._path(), newer)  # pyright: ignore[reportPrivateUsage]
        return True
    monkeypatch.setattr(hr.town, "type_text", stand_in(hr.town.type_text, type_text))
    hr.publish(as_bot(g), "broadcast")
    kept = hr.load() or {}
    assert kept["by"] == "Bob" and kept["rows"] == newer["rows"]
    assert kept["sent"] == {"Bob|system": "old", "Hero|broadcast": hr.message({"rows": ROWS})}


def _unread_report(*percents: float | None) -> dict[str, object]:
    return {"rows": [["highland %d wall" % (i + 1), p] for i, p in enumerate(percents)], "by": "Hero", "by_key": "Hero"}


def test_an_unread_place_is_never_reported_as_finished() -> None:
    from unclefarmer.engine import constructionscan
    for percents in [(None, None), (100.0, None)]:
        report = _unread_report(*percents)
        assert constructionscan.nothing_to_tell(report)
        assert constructionscan.message(report) != constructionscan.ALL_FINE
        assert constructionscan.ALL_FINE not in constructionscan.message_lines(report)
    report = _unread_report(40.0, None, None)
    assert not constructionscan.nothing_to_tell(report)
    assert constructionscan.message(report).endswith("40.0%; 2 couldn't be read")
    assert constructionscan.message_lines(report)[-1] == "2 couldn't be read"
    assert constructionscan.message(_unread_report(100.0)) == constructionscan.ALL_FINE


def test_a_long_report_keeps_room_for_the_unread_places() -> None:
    from unclefarmer.engine import constructionscan
    report = _unread_report(*([50.0] * 80 + [None]))
    line = constructionscan.message(report)
    assert len(line) <= constructionscan.LONG_TEXT and line.endswith("1 couldn't be read")
    lines = constructionscan.message_lines(report)
    assert len("\n".join(lines)) <= constructionscan.LONG_TEXT and lines[-1] == "1 couldn't be read"


def test_nothing_is_published_when_only_unread_places_are_left(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import constructionscan
    said: list[str] = []

    class Quiet:
        def log(self, text: str, speak: bool = False) -> None:
            said.append(text)

    def kept() -> dict[str, object]:
        return _unread_report(100.0, None)

    def mine(report: object, character: object) -> bool:
        return True

    def nobody(bot: object) -> str:
        return "Hero"

    monkeypatch.setattr(constructionscan, "load", kept)
    monkeypatch.setattr(constructionscan, "written_by", mine)
    monkeypatch.setattr(constructionscan.chores, "who", nobody)
    constructionscan.publish(Quiet(), "announcement")  # pyright: ignore[reportArgumentType]
    assert len(said) == 1 and "1 couldn't be read" in said[0]
