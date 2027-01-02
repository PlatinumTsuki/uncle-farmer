# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
# White-box tests: the window's chain methods on a stand-in frame (no wx window).
"""Run, Character chain, driven by the main window (gui/mainparts/chain.py): log the game's character
out for the next one, start each row's run, go on at its end, stop with Stop, end as chosen - and keep
the chain's game to the chain."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from conftest import Clock, as_bot, stand_in

from unclefarmer import daily, paths, settings
from test_gathering import Game
from unclefarmer.engine import activities, chain, gathering, resume
from unclefarmer.engine.runner import Run
from unclefarmer.gui.mainparts import carryon, chain as part
from unclefarmer.gui.mainparts.runs import run_text_and_profile

A, B = "Hero\x1fS1\x1f1", "Bob\x1fS1\x1f2"
ROWS = [chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid")]


class FakeRun:
    def __init__(self, pid: int, profile: str) -> None:
        self.pid, self.profile = pid, profile
        self.stop_event = threading.Event()
        self.ended_by_itself = False
        self.failed = False
        self.game_lost = False
        self.drop_spare: float | None = None
        self.in_chain = False
        self.end_kind = ""
        self.resume_row: Any = None
        self.place_only = False

    def stop(self) -> None:
        self.stop_event.set()


class Frame:
    """Just what the chain methods use; start() as RunsMixin.start does for the chain's checks."""
    destroyed = False
    chain_starting = False
    lost_pending = False        # nothing is disabled by a deletion (gui/mainparts/lostitems.py)

    def __init__(self, showing: str | None) -> None:
        self.games: list[tuple[int, str | None, Any]] = [(7, showing, None)]
        self.in_game: tuple[bool, str | None] | None = None   # the game's own answer, when set
        self.runs: dict[int, FakeRun] = {}
        self.items = [("plan", "Monkey"), ("plan", "Mermaid")]
        self.said: list[str] = []
        self.started: list[tuple[int, Any, str | None]] = []
        self.logged_out: list[tuple[int, str]] = []
        self.chain_state: chain.State | None = None
        self.chain_timer = None
        self.carry_queue: list[Any] = []
        self.clock = Clock()
        self.fail_start: str | None = None
        self.given: list[tuple[str | None, Any]] = []         # (character, the place each start was given)

    def selected_pid(self) -> int | None:
        return 7

    def refresh_games(self) -> None:
        pass

    def game_character(self, pid: int) -> tuple[bool, str | None]:
        """The game itself (link.character_in): here what it shows, unless a test says otherwise."""
        if self.in_game is not None:
            return self.in_game
        return next(((True, name) for p, name, _w in self.games if p == pid), (False, None))

    def say(self, text: str, run: Any = None, event: bool = False) -> None:
        self.said.append(text)

    def item_label(self, item: Any) -> str:
        return "%s %s" % item

    def fill_runs(self, select: Any = None) -> None:
        pass

    def Bind(self, *a: Any, **k: Any) -> None:
        pass

    def start(self, pid: int | None = None, item: Any = None, remote: bool = False, profile: str | None = None,
              resume_row: Any = None) -> str:
        pid = pid or 0
        if pid in self.runs:
            return "Already running."
        if self.chain_owns(pid, profile):
            return "That game is in a character chain"
        if self.fail_start:
            return self.fail_start
        self.started.append((pid, item, profile))
        self.given.append((profile, resume_row))
        run = FakeRun(pid, profile or "")
        run.resume_row = resume_row
        self.chain_adopt(run)
        self.runs[pid] = run
        self.games = [(pid, profile, None)]
        return "Starting"

    def chain_log_out(self, st: Any, key: str) -> None:
        self.logged_out.append((st.pid, key))


for name in ("start_chain", "cancel_chain", "chain_next", "chain_step", "chain_item", "chain_logged_out",
             "chain_run_ended", "chain_tick", "chain_over", "chain_owns", "chain_adopt", "chain_later",
             "chain_active", "chain_revived", "chain_log", "chain_row_off", "chain_hold", "chain_put_off",
             "chain_account_busy", "chain_gone", "chain_between_games", "chain_new_game", "chain_note_lost",
             "chain_place", "chain_keeps_place", "chain_leave_game", "chain_player_closed", "chain_look",
             "chain_kept_place"):
    setattr(Frame, name, getattr(part.ChainMixin, name))
Frame.drop_carry = carryon.CarryOnMixin.drop_carry


@pytest.fixture(autouse=True)
def later(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[Any]:
    monkeypatch.setattr(paths, "PROFILES", str(tmp_path))
    monkeypatch.setattr(chain, "CHAIN_FILE", str(tmp_path / "chain.json"))
    put_off: list[Any] = []
    monkeypatch.setattr(part.wx, "CallLater", lambda ms, fn, *a: put_off.append(fn))
    monkeypatch.setattr(part.wx, "CallAfter", lambda fn, *a: put_off.append(fn))
    monkeypatch.setattr(part.wx, "Timer", lambda owner: type("T", (), {"Start": lambda s, ms: None,
                                                                         "Stop": lambda s: None})())
    monkeypatch.setattr(daily, "plan", lambda app: (None, None))
    monkeypatch.setattr(part.gameinstall, "running_games", lambda: [(7, "")])    # the chain's game runs
    monkeypatch.setattr(settings, "is_profile_of", lambda game, key: game == key)
    monkeypatch.setattr(settings, "same_character", lambda a, b: a == b)
    monkeypatch.setattr(settings, "profile_display", lambda key: key.split("\x1f")[0])
    return put_off


def go(put_off: list[Any]) -> None:
    """Run what the chain put off (CallLater/CallAfter), as the window's loop would."""
    for _round in range(20):
        if not put_off:
            return
        put_off.pop(0)()


def going(later: list[Any], showing: str | None = A, end: str = "stay") -> Frame:
    chain.save(ROWS, end)
    f = Frame(showing)
    f.start_chain()
    go(later)
    return f


def ended(f: Frame, later: list[Any], **flags: Any) -> None:
    run = f.runs.pop(7)
    for k, v in flags.items():
        setattr(run, k, v)
    f.chain_run_ended(run)
    go(later)


def test_an_empty_chain_says_so() -> None:
    assert "empty" in Frame(A).start_chain()


def test_the_row_s_character_already_in_the_game_starts_at_once(later: list[Any]) -> None:
    f = going(later)
    assert f.started == [(7, ("plan", "Monkey"), A)] and f.logged_out == []
    assert f.runs[7].in_chain


def test_another_character_in_the_game_is_logged_out_first(later: list[Any]) -> None:
    f = going(later, showing=B)
    assert f.logged_out == [(7, B)] and f.started == []
    f.games = [(7, None, None)]                  # at the login screen now
    f.chain_logged_out(f.chain_state, None)
    go(later)
    assert f.started == [(7, ("plan", "Monkey"), A)]    # its run logs A in


def test_a_run_that_ended_by_itself_brings_the_next_character(later: list[Any]) -> None:
    f = going(later)
    ended(f, later, ended_by_itself=True)
    assert A in chain.done_today()
    assert f.logged_out == [(7, A)]                    # B's turn: A logged out first


@pytest.mark.parametrize("other_skill, other_item", [("Mining", "Iron Ore"), ("Collect Herbs", "Herbs")])
def test_gathering_chain_switches_characters_and_uses_their_saved_professions(
        later: list[Any], other_skill: str, other_item: str) -> None:
    chain.save([chain.Row(A, "gather"), chain.Row(B, "gather")], "stay")
    f = Frame(A)
    f.start_chain()
    go(later)

    for profile, skill, item in ((A, "Fishing", "Milkfish"), (B, other_skill, other_item)):
        _, selected, target = f.started[-1]
        text, selected_profile, error = run_text_and_profile(selected, target)
        assert (text, selected_profile, error) == ("gather\n", profile, None)
        place = gathering.places(gathering.DEFAULTS, skill)[0]
        cfg = dict(gathering.DEFAULTS, gang=False, sell=False, place=place["label"])
        settings.save_profile(profile, {"gathering": cfg})
        game = Game(vitality=2, profession=skill, gathered_item=item)
        game.p.update(settings.load_profile(profile))
        assert text is not None
        activities.run(as_bot(game), text.strip())
        assert game.travelled == [(place["map"], (place["x"], place["y"]))]
        assert game.bag[item] == 4 and game.vitality == 0
        assert {cast["skill"] for cast in game.casts} == {skill}
        ended(f, later, ended_by_itself=True)
        if profile == A:
            assert f.logged_out == [(7, A)]
            f.games = [(7, None, None)]
            f.chain_logged_out(f.chain_state, None)
            go(later)

    assert f.started == [(7, chain.GATHERING, A), (7, chain.GATHERING, B)]
    assert set(chain.done_today()) == {A, B}
    assert f.chain_state is None


def test_a_failed_gathering_row_is_not_marked_and_the_chain_advances(later: list[Any]) -> None:
    chain.save([chain.Row(A, "gather"), ROWS[1]], "stay")
    f = Frame(A)
    f.start_chain()
    go(later)
    # A tool can park in safety after throwing Stopped. Parking does not mean its work succeeded.
    ended(f, later, failed=True, ended_by_itself=True)
    assert f.chain_state is not None and f.chain_state.failed == {A: 1}
    assert A not in chain.done_today()
    ended(f, later, failed=True, ended_by_itself=True)
    assert f.logged_out == [(7, A)]
    assert f.chain_state is not None and f.chain_state.failed == {A: chain.TRIES}


def test_a_lost_gathering_run_is_reopened_and_adopted(later: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    chain.save([chain.Row(A, "gather"), ROWS[1]], "stay")
    f = Frame(A)
    f.start_chain()
    go(later)
    lost = Run("gather\n", "gather", 7, lambda *_: None, lambda *_: None)
    lost.kind, lost.profile, lost.in_chain, lost.game_lost = "tool", A, True, True
    f.s = {"restart_lost_games": True}
    f.killing_games = set[int]()
    f.back_on_line = lambda run, key: False
    f._reopen = carryon.CarryOnMixin._reopen.__get__(f)
    monkeypatch.setattr(settings, "automatic_login_profiles", stand_in(settings.automatic_login_profiles,
                                                                       lambda: [(A, "test@example.invalid")]))
    monkeypatch.setattr(carryon.gameinstall, "running_games", stand_in(carryon.gameinstall.running_games, lambda: []))
    def queue(rows: Any, *, ours_only: bool) -> None:
        assert ours_only
        f.carry_queue.extend((key, row, item, f.clock.time()) for key, row, item in rows)
    f.carry_on = queue
    carryon.CarryOnMixin.revive.__get__(f)(lost)
    assert [(key, row, item) for key, row, item, _since in f.carry_queue] == [(A, {}, chain.GATHERING)]
    assert resume.get(A) is None
    ended(f, later, game_lost=True)
    assert f.chain_state is not None and f.chain_state.waiting
    f.games = [(9, None, None)]
    f.start(9, chain.GATHERING, profile=A)
    assert f.runs[9].in_chain and f.chain_state.pid == 9 and not f.chain_state.waiting


def test_gathering_can_run_after_the_farming_cutoff(later: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(daily, "plan", lambda app: (None, "00:00"))
    chain.save([ROWS[0], chain.Row(B, "gather")], "stay")
    f = Frame(B)
    f.start_chain()
    go(later)
    assert f.started == [(7, chain.GATHERING, B)]
    ended(f, later, ended_by_itself=True)
    assert set(chain.done_today()) == {B}
    assert f.chain_state is None


def test_stop_ends_the_chain(later: list[Any]) -> None:
    f = going(later)
    f.runs[7].stop()
    ended(f, later)
    assert f.chain_state is None and f.logged_out == [] and chain.done_today() == {}


@pytest.mark.parametrize("kind", ["called_away", "player"])
def test_come_home_or_the_player_s_own_character_end_the_chain(later: list[Any], kind: str) -> None:
    # come/home: the character stays with whoever called it; another character came in: the game is theirs
    f = going(later)
    ended(f, later, end_kind=kind)
    assert f.chain_state is None and f.logged_out == []
    assert any("called away, or a player took its game" in s for s in f.said)    # nobody pressed Stop


def test_the_daily_stop_ends_the_chain_with_its_own_reason(later: list[Any]) -> None:
    f = going(later)
    ended(f, later, end_kind="day_over")
    assert f.chain_state is None and any("the day's farming is over" in s for s in f.said)


@pytest.mark.parametrize("gathers, kind", [(False, "day_over"), (True, "day_over"), (True, "")])
def test_a_row_whose_dungeons_passed_the_reset_farms_nothing_more(later: list[Any], gathers: bool,
                                                                  kind: str) -> None:
    rows = [*ROWS, chain.Row("Ann\x1fS1\x1f3", "gather")] if gathers else ROWS
    chain.save(rows, "stay")
    f = Frame(A)
    f.start_chain()
    go(later)
    # (the new day: nothing is blocked, and no character has a mark; a safety stop keeps its own end)
    ended(f, later, crossed_reset=True, ended_by_itself=True, end_kind=kind)
    assert B not in [profile for _pid, profile in f.logged_out] and B not in chain.done_today()
    if not gathers:
        assert f.chain_state is None and any("the day's farming is over" in s for s in f.said)
    else:
        assert f.chain_state is not None and f.chain_state.current == rows[2]


def test_drop_time_already_used_up_counts_as_done(later: list[Any]) -> None:
    f = going(later)
    ended(f, later, end_kind="done")
    assert A in chain.done_today() and f.logged_out == [(7, A)]


def test_next_by_private_message_moves_on(later: list[Any]) -> None:
    f = going(later)
    assert f.chain_next(7) is not None
    ended(f, later)
    assert A in chain.done_today() and f.logged_out == [(7, A)]


def test_another_run_can_t_take_the_chain_s_game(later: list[Any]) -> None:
    f = going(later, showing=B)                         # logging B out: no run in the game meanwhile
    assert f.chain_owns(7, B)
    assert "character chain" in f.start(7, ("plan", "Mermaid"), profile=B)
    assert f.started == []


def test_the_carried_on_run_of_the_row_is_the_row_s_again(later: list[Any]) -> None:
    f = going(later)
    f.carry_queue = [(A, {}, ("plan", "Monkey"), 0.0)]  # revive is opening A's game again
    ended(f, later, game_lost=True)
    st = f.chain_state
    assert st is not None and st.waiting
    f.games = [(9, None, None)]
    f.start(9, ("plan", "Monkey"), profile=A)            # the carry-on, in the game opened again
    assert f.runs[9].in_chain and st.pid == 9 and not st.waiting


def test_a_lost_game_revive_won_t_open_again_moves_on(later: list[Any]) -> None:
    f = going(later)
    ended(f, later, game_lost=True)                     # nothing queued: no wait
    st = f.chain_state
    assert st is not None and not st.waiting and st.failed == {A: 1}


def gone_then_opened(f: Frame, monkeypatch: pytest.MonkeyPatch, games: list[int]) -> list[str]:
    """The chain's game closed for good: the window opens another (9) for the row that asks."""
    asked: list[str] = []

    def window(profile: str, ours_only: bool = False) -> tuple[int | None, str]:
        assert ours_only                                  # never a game the player has at its login screen
        asked.append(profile)
        if len(asked) == 1:
            return None, "opening a game for it"
        f.games, games[:] = [(9, None, None)], [9]
        return 9, ""
    f.automatic_login_window = window                     # type: ignore[attr-defined]
    monkeypatch.setattr(part.gameinstall, "running_games", lambda: [(pid, "") for pid in games])
    return asked


@pytest.mark.parametrize("why", ["revive won't open it", "the carry-on never came"])
def test_a_lost_game_not_opened_again_gets_another_for_the_next_character(
        later: list[Any], monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    # (the chain stopped there with "its game isn't running any more")
    f = going(later)
    st = f.chain_state
    assert st is not None
    st.failed[A] = chain.TRIES - 1                        # Hero's last try: Bob's turn next
    games: list[int] = []
    asked = gone_then_opened(f, monkeypatch, games)
    f.games = []
    if why == "revive won't open it":
        ended(f, later, game_lost=True)
    else:
        f.carry_queue = [(A, {}, ("plan", "Monkey"), 0.0)]
        ended(f, later, game_lost=True)
        f.carry_queue = []
        f.clock.advance(61)
        f.chain_tick()
        go(later)
    assert f.chain_state is st and asked == [B, B]
    assert "Character chain: Bob is waiting: opening a game for it" in f.said
    assert st.pid == 9 and not st.lost_game and f.started[-1] == (9, ("plan", "Mermaid"), B)


def test_a_lost_game_that_still_runs_but_is_mute_is_left_for_another(
        later: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    f = going(later)
    st = f.chain_state
    assert st is not None
    st.failed[A] = chain.TRIES - 1
    games = [7]                                           # its process still runs, and answers nothing
    asked = gone_then_opened(f, monkeypatch, games)
    f.our_games = {7}                                     # type: ignore[attr-defined]
    f.in_game = (False, None)

    def window(profile: str, ours_only: bool = False) -> tuple[int | None, str]:
        assert 7 not in f.our_games                       # type: ignore[attr-defined] - never picked again
        asked.append(profile)
        f.in_game, f.games = None, [(9, None, None)]
        games[:] = [7, 9]
        return 9, ""
    f.automatic_login_window = window                     # type: ignore[attr-defined]
    ended(f, later, game_lost=True)
    assert "Character chain: its game doesn't answer, so the chain goes on in another one" in f.said
    assert asked == [B] and f.chain_state is st and f.started[-1] == (9, ("plan", "Mermaid"), B)


def test_stop_ends_a_chain_that_left_a_mute_game(later: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    f = going(later)
    st = f.chain_state
    assert st is not None
    f.in_game = (False, None)
    f.automatic_login_window = lambda profile, ours_only=False: (None, "no game yet")   # type: ignore[attr-defined]
    monkeypatch.setattr(part.gameinstall, "running_games", lambda: [(7, "")])
    ended(f, later, game_lost=True)
    assert st.pid == 0 and f.chain_between_games()        # type: ignore[attr-defined] - Stop anywhere
    assert f.cancel_chain()
    go(later)
    assert f.chain_state is None and len(f.started) == 1


def test_a_game_the_player_closed_by_force_gets_no_other(later: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    f = going(later)
    f.automatic_login_window = lambda *a, **k: pytest.fail("no game is opened")      # type: ignore[attr-defined]
    monkeypatch.setattr(part.gameinstall, "running_games", lambda: [])
    f.games = []
    ended(f, later, game_lost=True, closed_by_force=True)
    assert f.chain_state is None and f.said[-1] == "The character chain stopped: its game isn't running any more."


def test_a_failed_logout_stops_the_chain_and_says_why(later: list[Any]) -> None:
    f = going(later, showing=B)
    f.chain_logged_out(f.chain_state, "the game's dialogs can't be read")
    assert f.chain_state is None and any("dialogs can't be read" in s for s in f.said)


def test_steps_of_a_stopped_chain_don_t_drive_a_new_one(later: list[Any]) -> None:
    chain.save(ROWS, "stay")
    f = Frame(B)
    f.start_chain()
    old = f.chain_state
    f.cancel_chain()
    f.start_chain()                                     # started again before the old step came
    go(later)
    assert len(f.logged_out) == 1                       # one logout, for the new chain
    assert old is not f.chain_state
    f.chain_logged_out(old, None)                       # the old chain's logout answering late
    go(later)
    assert f.started == []


def test_a_slow_game_list_is_read_again_before_the_chain_gives_up(later: list[Any]) -> None:
    chain.save(ROWS, "stay")
    f = Frame(A)
    f.games = []
    f.start_chain()
    go(later)
    assert f.chain_state is None                        # gone after MISSING_MOST readings, not one
    assert sum(1 for s in f.said if "isn't running any more" in s) == 1


def test_every_character_done_closes_the_game_when_asked(later: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    for r in ROWS:
        chain.mark(r.profile, 0.0)
    sent: list[str] = []

    class Link:
        def __init__(self, pid: int, timeout: float) -> None:
            pass

        def __enter__(self) -> "Link":
            return self

        def __exit__(self, *a: Any) -> None:
            pass

        def send(self, line: str) -> str:
            sent.append(line)
            return "ok"
    monkeypatch.setattr(part, "AgentLink", Link)
    f = going(later, end="close")
    assert sent == ["arm", "closegame"] and f.chain_state is None
    assert any("every character has farmed today" in s for s in f.said)


def test_a_row_that_doesn_t_start_counts_as_failed_and_the_chain_goes_on(later: list[Any]) -> None:
    chain.save(ROWS, "stay")
    f = Frame(None)
    f.fail_start = "The game isn't there"
    f.start_chain()
    go(later)
    assert f.chain_state is None
    assert any("couldn't farm today: Hero, Bob" in s for s in f.said)    # not "every character has farmed"


def test_the_watch_moves_on_from_a_run_that_never_showed_up(later: list[Any]) -> None:
    f = going(later)
    st = f.chain_state
    assert st is not None
    f.runs.clear()                                      # its end was never heard
    f.clock.advance(part.START_MOST + 1)
    f.chain_tick()
    go(later)
    assert st.failed.get(A) == 1


def test_the_next_character_comes_half_a_second_after_the_last_one(later: list[Any],
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """Measured in the game: no wait for the game's connection to close after Switch account."""
    waits: list[int] = []
    monkeypatch.setattr(part.wx, "CallLater", lambda ms, fn, *a: (waits.append(ms), later.append(fn)))
    f = going(later)
    ended(f, later, ended_by_itself=True)
    assert f.logged_out == [(7, A)]
    f.games = [(7, None, None)]
    f.chain_logged_out(f.chain_state, None)
    go(later)
    assert f.started[-1][2] == B
    assert waits == [part.NEXT_MS, part.NEXT_MS] and part.NEXT_MS <= 500
    assert not hasattr(part, "gone_world") and not hasattr(part, "NOWORLD_WAIT")


# ---------------------------------------------------------------- the game itself decides, not the list's rows
def test_a_row_still_naming_the_last_character_is_not_logged_out_again(later: list[Any]) -> None:
    chain.save(ROWS, "stay")
    f = Frame(B)                                      # the row says B (a reading kept for the screen)...
    f.in_game = (True, None)                          # ...the game itself: nobody in
    f.start_chain()
    go(later)
    assert f.logged_out == [] and f.started == [(7, ("plan", "Monkey"), A)]


def test_a_game_that_doesn_t_answer_never_has_its_character_logged_out(later: list[Any]) -> None:
    chain.save(ROWS, "stay")
    f = Frame(B)
    f.in_game = (False, None)
    f.start_chain()
    go(later)
    assert f.logged_out == [] and f.started == [] and f.chain_state is None


class Armed:
    """A game link that takes orders; the logout runs on a bot that remembers its stop event."""
    def __init__(self, **_k: Any) -> None:
        pass

    def __enter__(self) -> Armed:
        return self

    def __exit__(self, *_a: Any) -> None:
        pass

    def send(self, line: str) -> str:
        return "armed"


def test_stop_during_the_logout_stops_the_logout_too(later: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import bot as bots
    from unclefarmer.engine import logout
    seen: list[Any] = []
    inside = threading.Event()

    class StubBot:
        def __init__(self, _link: Any, _profile: Any, _log: Any, stop_event: threading.Event, **_k: Any) -> None:
            self.stop_event = stop_event
            seen.append(self)

    def slow_logout(b: StubBot) -> str | None:
        inside.set()
        b.stop_event.wait(5)
        return None
    monkeypatch.setattr(bots, "Bot", StubBot)
    monkeypatch.setattr(logout, "log_out", slow_logout)
    monkeypatch.setattr(part, "AgentLink", Armed)
    f = going(later, showing=B)
    assert f.chain_state is not None
    part.ChainMixin.chain_log_out(cast(Any, f), f.chain_state, B)      # the real one: a worker thread of its own
    assert inside.wait(5)
    f.cancel_chain()                                        # Stop, between two characters
    assert seen[0].stop_event.wait(2)                       # the logout hears it and ends
    for _round in range(100):                               # its worker thread reports back, then is done
        if later:
            break
        time.sleep(0.05)
    assert later, "the logout thread never reported back"
    assert f.chain_state is None


def test_a_stopped_chain_s_logout_does_not_stop_the_next_chain_s(later: list[Any]) -> None:
    f = going(later, showing=B)
    first = f.chain_state
    assert first is not None
    f.cancel_chain()
    f.start_chain()
    second = f.chain_state
    assert second is not None and second is not first
    assert first.stop.is_set() and not second.stop.is_set()


# ---------------------------------------------------------------- a row's lost run: its new try carries on
NIGHT = {"item": "plan:Monkey", "text": "x", "path": [{"i": 4}], "before_done": True}
CHAINED = ("Couldn't carry on plan Monkey for Hero: why. Its place is kept: the character chain carries on "
           "from there at its next try.")


def place_of(row: dict[str, Any] | None) -> list[Any]:
    assert row is not None
    return [row["item"], row.get("path"), row.get("before_done")]


def test_a_row_never_lost_starts_from_its_beginning(later: list[Any]) -> None:
    resume.save(A, dict(NIGHT))                       # (a place kept from before the chain: a fresh start)
    f = going(later)
    assert f.given == [(A, None)]


def test_a_new_try_of_a_lost_row_carries_on_from_its_place(later: list[Any]) -> None:
    f = going(later)
    resume.save(A, dict(NIGHT))                       # what the run's end keeps of a lost game
    ended(f, later, game_lost=True)                   # not opened again: tried again
    assert [p for p, _row in f.given] == [A, A]
    assert place_of(f.given[-1][1]) == ["plan:Monkey", [{"i": 4}], True]


@pytest.mark.parametrize("kept", [
    None,                                             # no place: it ended by itself, or was stopped
    dict(NIGHT, item="plan:Caves"),                   # another plan's
    dict(NIGHT, day="2000-01-01"),                    # an earlier game day's
])
def test_a_new_try_without_this_row_s_place_of_today_starts_over(later: list[Any], kept: dict[str, Any] | None) -> None:
    f = going(later)
    if kept is not None:
        resume.save(A, dict(kept))
    ended(f, later, game_lost=True)
    assert f.given == [(A, None), (A, None)]


def test_a_carry_on_given_up_keeps_the_place_for_the_row_s_new_try(later: list[Any]) -> None:
    # (no game could be opened for it: forgotten before, and the new try bought and sold again)
    f = going(later)
    st = f.chain_state
    assert st is not None
    resume.save(A, dict(NIGHT))
    f.carry_queue = [(A, dict(NIGHT), ("plan", "Monkey"), 0.0)]
    ended(f, later, game_lost=True)
    assert st.waiting
    f.carry_queue = []
    carryon._give_up(f, A, dict(NIGHT), ("plan", "Monkey"), "why", False)
    assert f.said[-1] == CHAINED and resume.get(A) is not None
    f.clock.advance(61)
    f.chain_tick()
    go(later)
    assert place_of(f.given[-1][1]) == ["plan:Monkey", [{"i": 4}], True] and f.given[-1][0] == A


def test_a_run_lost_before_its_first_save_keeps_the_place_given_up(later: list[Any]) -> None:
    f = going(later)
    f.carry_queue = [(A, {}, ("plan", "Monkey"), 0.0)]
    ended(f, later, game_lost=True)
    f.carry_queue = []
    carryon._give_up(f, A, {"item": "plan:Monkey", "text": "x"}, ("plan", "Monkey"), "why", False)
    assert (resume.get(A) or {}).get("item") == "plan:Monkey"


def test_the_last_try_s_carry_on_given_up_is_forgotten_as_before(later: list[Any]) -> None:
    f = going(later)
    st = f.chain_state
    assert st is not None
    st.failed[A] = chain.TRIES - 1                    # no try after this one
    resume.save(A, dict(NIGHT))
    f.carry_queue = [(A, dict(NIGHT), ("plan", "Monkey"), 0.0)]
    ended(f, later, game_lost=True)
    f.carry_queue = []
    carryon._give_up(f, A, dict(NIGHT), ("plan", "Monkey"), "why", False)
    assert f.said[-1] == "Couldn't carry on plan Monkey for Hero: why" and resume.get(A) is None


def test_a_wait_too_long_takes_the_queued_carry_on_over(later: list[Any]) -> None:
    # (left in the queue, it started the plan a second time once its game came)
    f = going(later)
    f.carry_queue = [(A, dict(NIGHT), ("plan", "Monkey"), 0.0)]
    ended(f, later, game_lost=True)
    assert resume.get(A) is None                      # lost before its first save
    f.clock.advance(part.WAIT_MOST + 1)
    f.chain_tick()
    go(later)
    assert f.carry_queue == [] and place_of(f.given[-1][1]) == ["plan:Monkey", [{"i": 4}], True]


def test_a_day_s_restarts_used_up_keep_the_place_of_a_row_the_chain_tries_again(later: list[Any]) -> None:
    f = going(later)
    resume.save(A, dict(NIGHT))
    for _n in range(resume.RESTARTS_MOST):
        resume.note_restart(A)
    run = f.runs[7]
    run.kind, run.title = "plan", "Monkey"            # type: ignore[attr-defined]
    run.text, run.before_places, run.resume_row, run.bot = "farm", {}, None, None     # type: ignore[attr-defined]
    carryon._open_again(f, run, A, ("plan", "Monkey"))       # type: ignore[arg-type]
    assert resume.get(A) is not None and "the run ends here" in f.said[-1]
    ended(f, later, game_lost=True)
    assert place_of(f.given[-1][1]) == ["plan:Monkey", [{"i": 4}], True]
    st = f.chain_state
    assert st is not None and st.failed == {A: 1}
    carryon._open_again(f, f.runs[7], A, ("plan", "Monkey"))       # type: ignore[arg-type]  # (the last try)
    assert resume.get(A) is None


def test_a_gathering_row_s_new_try_keeps_the_bag_the_first_began_with(later: list[Any]) -> None:
    chain.save([chain.Row(A, "gather"), ROWS[1]], "stay")
    f = Frame(A)
    f.start_chain()
    go(later)
    f.runs[7].bot = SimpleNamespace(bag_start={101: 3}, bag_start_unknown=False)    # type: ignore[attr-defined]
    ended(f, later, game_lost=True)
    assert f.given[-1] == (A, {"bag_start": {"#101": 3}})
    ended(f, later, game_lost=True)                   # lost again before it read anything: still that bag
    st = f.chain_state
    assert st is not None and st.kept[A] == (A, {"bag_start": {"#101": 3}})


def test_a_new_try_s_place_is_not_a_game_opened_again(later: list[Any]) -> None:
    # (a plain login failure of it was a lost game: the chain's game closed and opened again)
    f = going(later)
    first = f.runs[7]
    resume.save(A, dict(NIGHT))
    ended(f, later, game_lost=True)
    assert not first.place_only and f.runs[7].place_only and f.runs[7].resume_row


def given_up(f: Frame, later: list[Any], busy: bool = False) -> None:
    """The row's lost run given up by the window, its place kept for the chain's new try."""
    resume.save(A, dict(NIGHT))
    f.carry_queue = [(A, dict(NIGHT), ("plan", "Monkey"), 0.0)]
    ended(f, later, game_lost=True)
    f.carry_queue = []
    carryon._give_up(f, A, dict(NIGHT), ("plan", "Monkey"), "why", busy)
    assert resume.get(A) is not None


def test_the_player_s_stop_takes_away_a_place_kept_for_the_chain_alone(later: list[Any]) -> None:
    # (it was offered, and accepted by itself, at the next start: the stopped run went on)
    f = going(later)
    given_up(f, later)
    assert f.cancel_chain() and resume.get(A) is None


def test_the_place_kept_with_the_account_in_use_stays_after_a_stop(later: list[Any]) -> None:
    f = going(later)
    given_up(f, later, busy=True)
    f.cancel_chain()
    assert resume.get(A) is not None


def test_a_place_written_since_is_not_taken_away_with_the_chain(later: list[Any]) -> None:
    f = going(later)
    given_up(f, later)
    resume.save(A, dict(NIGHT, path=[{"i": 9}]))      # a later run of Hero's
    f.cancel_chain()
    assert (resume.get(A) or {}).get("path") == [{"i": 9}]


@pytest.mark.parametrize("how", ["a wait too long", "restarts used up"])
def test_the_other_places_kept_for_the_chain_go_with_its_stop_too(later: list[Any], how: str) -> None:
    f = going(later)
    if how == "a wait too long":
        f.carry_queue = [(A, dict(NIGHT), ("plan", "Monkey"), 0.0)]
        ended(f, later, game_lost=True)
        f.clock.advance(part.WAIT_MOST + 1)
        f.chain_tick()
        f.runs.clear()
    else:
        resume.save(A, dict(NIGHT))
        for _n in range(resume.RESTARTS_MOST):
            resume.note_restart(A)
        run = f.runs[7]
        run.kind, run.title = "plan", "Monkey"        # type: ignore[attr-defined]
        run.text, run.before_places, run.resume_row, run.bot = "farm", {}, None, None     # type: ignore[attr-defined]
        carryon._open_again(f, run, A, ("plan", "Monkey"))       # type: ignore[arg-type]
    assert resume.get(A) is not None
    f.cancel_chain()
    assert resume.get(A) is None
