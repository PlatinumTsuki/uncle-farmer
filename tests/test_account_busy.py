# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
# White-box tests: the window's chain, transfer and carry-on methods on stand-in frames (no wx window).
"""While an account is in use on its server, the character chain, the arnebia transfer and a run carried
on wait, as a schedule does, rather than putting the character that has it out of the game."""

from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from conftest import Clock

from unclefarmer import daily, paths, settings
from unclefarmer.engine import chain, resume, runner as R, transfer
from unclefarmer.engine.botparts.base import Stopped
from test_restarts import carried_on, ReconnectLink

pytest.importorskip("wx")

from test_chain_window import A, B, Frame as ChainFrame, go  # noqa: E402
from test_transfer_window import Frame as TransferFrame, PAIR, PAYER, MAIN  # noqa: E402
from unclefarmer.gui.mainparts import carryon, chain as chain_part, runs as runs_part  # noqa: E402
from unclefarmer.gui.mainparts import games as games_part, talk as talk_part  # noqa: E402
from unclefarmer.gui.mainparts import transfer as transfer_part  # noqa: E402

CARL = "Carl\x1fS1\x1f3"        # on the account of A, B, PAYER and MAIN
EVE = "Eve\x1fS2\x1f4"          # ... too, on the other server
SHARED = "farmers@example.com"
ACCOUNTS = {A: SHARED, B: SHARED, CARL: SHARED, EVE: SHARED, PAYER: SHARED, MAIN: SHARED}


@pytest.fixture(autouse=True)
def later(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[Any]:
    monkeypatch.setattr(paths, "PROFILES", str(tmp_path))
    monkeypatch.setattr(chain, "CHAIN_FILE", str(tmp_path / "chain.json"))
    put_off: list[Any] = []
    for part in (chain_part, transfer_part):
        monkeypatch.setattr(part.wx, "CallLater", lambda ms, fn, *a: put_off.append(fn))
        monkeypatch.setattr(part.wx, "CallAfter", lambda fn, *a: put_off.append(fn))
        monkeypatch.setattr(part.wx, "Timer", lambda owner: SimpleNamespace(
            Start=lambda ms: None, Stop=lambda: None, IsRunning=lambda: False))
    monkeypatch.setattr(daily, "plan", lambda app: (None, None))
    real = settings.load_profile

    def load(key: str) -> dict[str, Any]:
        return {**real(key), "login_email": ACCOUNTS.get(key, "")}
    monkeypatch.setattr(settings, "load_profile", load)
    monkeypatch.setattr(runs_part, "account_in", lambda pid: ("", ""))
    transfer.save_settings({**transfer.DEFAULTS, "payer": PAYER, "receiver": MAIN})
    return put_off


def once(put_off: list[Any]) -> None:
    """One step of what was put off: a wait puts the next look off again, for ever."""
    for fn in [put_off.pop(0) for _ in range(len(put_off))]:
        fn()


# ---------------------------------------------------------------- the character chain
def chain_at_b(later: list[Any], *games: tuple[int, str | None]) -> ChainFrame:
    """A chain whose next row is B (A is done today), with these games beside its own (7)."""
    chain.save([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid")], "stay")
    chain.mark(A, 0.0)
    f = ChainFrame(A)
    f.games += [(pid, name, None) for pid, name in games]
    f.start_chain()
    once(later)
    return f


def test_the_chain_waits_while_the_account_is_in_another_game(later: list[Any]) -> None:
    f = chain_at_b(later, (8, CARL))
    assert f.logged_out == [] and f.started == [] and f.chain_state is not None and f.chain_state.phase == "held"
    assert f.said[-1] == "Character chain: Bob - S1 is waiting: Carl - S1 is using the same account"
    said = len(f.said)
    once(later)
    assert len(f.said) == said and f.logged_out == []               # said once, looked at again
    assert runs_part.account_user(f, B, own_game=7) == "Carl - S1"       # the waiting chain counts for nobody
    del f.games[1]                                                  # Carl's game closed
    once(later)
    assert f.logged_out == [(7, A)] and f.chain_state.phase == "logout" and f.chain_state.held == 0.0


PUT_OFF = "Character chain: Bob - S1 goes to the end of the chain for one more try: Carl - S1 is using the same account"
LEFT_OUT = "Character chain: Bob - S1 didn't start: Carl - S1 is using the same account"


def wait_it_out(f: ChainFrame, later: list[Any]) -> None:
    """The row waits for as long as it may, and the chain's next step after that."""
    f.clock.advance(runs_part.ACCOUNT_MOST + 1)
    once(later)
    once(later)


def test_a_row_held_for_a_quarter_of_an_hour_is_tried_once_more_then_left_out(later: list[Any]) -> None:
    f = chain_at_b(later, (8, CARL))
    wait_it_out(f, later)
    assert f.said[-2:] == [PUT_OFF, "Character chain: Bob - S1 is waiting: Carl - S1 is using the same account"]
    assert f.chain_state is not None and f.chain_state.failed == {}     # (the only one left: waited for again)
    wait_it_out(f, later)
    go(later)
    assert f.started == [] and f.logged_out == [] and LEFT_OUT in f.said
    assert f.chain_state is None and any("couldn't farm today: Bob - S1" in s for s in f.said)


def held_first(later: list[Any]) -> ChainFrame:
    """A chain of Bob, then Hero (in the chain's game), Bob's account in use in another game."""
    chain.save([chain.Row(B, "plan", "Mermaid"), chain.Row(EVE, "plan", "Monkey")], "stay")
    f = ChainFrame(EVE)                       # Eve: the same account on the other server, holds nothing
    f.games.append((8, CARL, None))
    f.start_chain()
    once(later)
    return f


def test_the_others_go_first_and_the_character_put_off_comes_last(later: list[Any]) -> None:
    f = held_first(later)
    wait_it_out(f, later)
    assert PUT_OFF in f.said and [p for _pid, _item, p in f.started] == [EVE]
    assert chain.load()[0][0].profile == B                              # the saved chain keeps its order
    del f.games[1:]                                                     # Carl's game closed meanwhile
    run = f.runs.pop(7)
    run.ended_by_itself = True
    f.chain_run_ended(run)                                              # type: ignore[arg-type]
    go(later)
    assert f.logged_out == [(7, EVE)]                                   # then Bob, as asked
    f.games = [(7, None, None)]
    f.chain_logged_out(f.chain_state, None)
    go(later)
    assert [p for _pid, _item, p in f.started] == [EVE, B]


def test_a_carried_on_row_given_up_for_its_account_is_put_off_too(later: list[Any]) -> None:
    f = held_first(later)
    del f.games[1]                                                      # free: Bob's row starts
    once(later)
    f.games = [(7, None, None)]
    f.chain_logged_out(f.chain_state, None)
    once(later)
    st = f.chain_state
    assert st is not None and st.current is not None and st.current.profile == B
    f.carry_queue = [(B, {}, ("plan", "Mermaid"), f.clock.time())]     # its game was lost: carried on
    run = f.runs.pop(7)
    run.game_lost = True
    f.chain_run_ended(run)                                              # type: ignore[arg-type]
    assert st.waiting
    f.carry_queue = []                                                  # ... and given up, the account in use
    f.chain_account_busy(EVE, "x")                                      # (another character's: nothing)
    assert st.waiting
    f.chain_account_busy(B, "Carl - S1 is using the same account")
    assert not st.waiting and f.said[-1] == PUT_OFF and [r.profile for r in st.rows] == [EVE, B]
    assert st.failed == {}
    once(later)
    assert st.current.profile == EVE                                    # on with the next one


def test_put_at_the_end_once_only() -> None:
    st = chain.State(1, [chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid"),
                         chain.Row(CARL, "gather")])
    assert chain.put_at_end(st, A) and [r.profile for r in st.rows] == [B, CARL, A]
    assert not chain.put_at_end(st, A)
    assert chain.put_at_end(st, B) and [r.profile for r in st.rows] == [CARL, A, B]


def test_a_carried_on_run_given_up_for_its_account_tells_the_chain() -> None:
    told: list[tuple[str, str]] = []
    w = Carry((8, CARL))
    w.chain_account_busy = lambda key, why: told.append((key, why))        # type: ignore[attr-defined]
    w.carry_tick()
    assert told == []
    w.clock.advance(runs_part.ACCOUNT_MOST)
    w.carry_tick()
    assert told == [(A, "Carl - S1 is using the same account")]


def test_the_chain_s_own_game_holds_nothing_against_its_next_row(later: list[Any]) -> None:
    f = chain_at_b(later)                                           # A, of the same account, is in it
    assert f.logged_out == [(7, A)]


def test_the_other_server_s_character_doesnt_hold_the_chain(later: list[Any]) -> None:
    f = chain_at_b(later, (8, EVE))
    assert f.logged_out == [(7, A)]


@pytest.mark.parametrize("field, why", [
    ("games", "Bob - S1 is in another game"),
    ("runs", "Bob - S1's game is busy with Caves"),
])
def test_the_row_s_own_character_elsewhere_is_waited_for(later: list[Any], field: str, why: str) -> None:
    chain.save([chain.Row(B, "plan", "Mermaid")], "stay")
    f = ChainFrame(None)
    if field == "games":
        f.games.append((8, B, None))
    else:
        f.runs[8] = SimpleNamespace(profile=B, title="Caves")   # type: ignore[assignment]
    f.start_chain()
    once(later)
    assert f.started == [] and f.said[-1] == "Character chain: Bob - S1 is waiting: " + why


def test_the_row_in_the_chain_s_own_game_needs_no_login_and_starts(later: list[Any]) -> None:
    chain.save([chain.Row(B, "plan", "Mermaid")], "stay")
    f = ChainFrame(B)
    f.games.append((8, CARL, None))                 # (whatever a stale row says: no login comes of it)
    f.start_chain()
    go(later)
    assert [p for _pid, _item, p in f.started] == [B]


def test_stop_ends_a_chain_that_waits(later: list[Any]) -> None:
    f = chain_at_b(later, (8, CARL))
    assert f.chain_active(7) and f.cancel_chain()
    go(later)
    assert f.chain_state is None and f.started == [] and f.logged_out == []


def test_a_chain_row_s_lost_run_waiting_for_the_account_is_not_given_up_by_the_chain(later: list[Any]) -> None:
    f = chain_at_b(later)
    st = f.chain_state
    assert st is not None and st.current is not None
    st.phase, st.waiting = "", f.clock.time()
    f.carry_held = {B: (f.clock.time(), "Carl is using the same account")}
    f.clock.advance(chain_part.WAIT_MOST + 60)
    f.chain_tick()
    assert st.waiting == f.clock.time() and st.failed == {}


def test_a_chain_doesnt_wait_for_a_run_that_waits_for_the_account_itself(later: list[Any]) -> None:
    # Carl's unfinished run waits because Hero is in the chain's game: waiting for Carl in turn, the
    # chain would never log Hero out, and both were given up after a quarter of an hour
    chain.save([chain.Row(A, "plan", "Monkey"), chain.Row(B, "plan", "Mermaid")], "stay")
    chain.mark(A, 0.0)
    f = ChainFrame(A)
    f.carry_queue = [(CARL, {"item": "plan:Night"}, ("plan", "Night"), f.clock.time())]
    f.carry_held = {CARL: (f.clock.time(), "Hero is using the same account")}
    f.start_chain()
    once(later)
    assert f.logged_out == [(7, A)] and not any("is waiting" in s for s in f.said)
    assert runs_part.game_login_wait(f, 7, B) is None
    f.carry_held = {}                               # one still only asked for counts as before
    assert runs_part.game_login_wait(f, 7, B) == "Carl - S1 is using the same account"


# ---------------------------------------------------------------- the arnebia transfer
def test_the_transfer_waits_while_the_account_is_in_another_game(later: list[Any]) -> None:
    f = TransferFrame(None)
    f.games.append((8, CARL, None))
    f.start_transfer()
    once(later)
    assert f.halves == [] and f.transfer_job is not None and f.transfer_job.phase == "held"
    assert f.said[-1] == "Arnebia transfer: Hero - S1 is waiting: Carl - S1 is using the same account"
    said = len(f.said)
    once(later)
    assert len(f.said) == said and f.halves == []
    del f.games[1]
    once(later)
    assert f.halves == [("give", PAYER)] and f.transfer_job.held == 0.0


def test_a_transfer_held_for_a_quarter_of_an_hour_stops_and_keeps_its_place(later: list[Any]) -> None:
    transfer.save_state(PAIR, transfer.State(stored=[5], spent=60000))
    f = TransferFrame(None)
    f.games.append((8, CARL, None))
    f.start_transfer()
    once(later)
    f.clock.advance(runs_part.ACCOUNT_MOST + 1)
    go(later)
    assert f.transfer_job is None and f.halves == []
    assert f.said[-1] == ("The arnebia transfer stopped: Carl - S1 is using the same account. "
                          "Start carries on where it was.")
    assert transfer.load_state(PAIR).stored == [5]


def test_the_transfer_s_own_pair_doesnt_hold_it(later: list[Any]) -> None:
    f = TransferFrame(PAYER)                    # the payer in its game, the main character's turn
    transfer.save_state(PAIR, transfer.State(stored=[5]))
    f.start_transfer()
    go(later)
    assert f.logged_out == [PAYER]


def test_a_chain_and_a_transfer_of_one_account_never_wait_for_each_other(later: list[Any]) -> None:
    chain.save([chain.Row(B, "plan", "Mermaid")], "stay")
    c = ChainFrame(None)
    c.start_chain()
    job = transfer_part.Job(9, PAIR, phase="", character=PAYER)      # between two halves, in game 9
    c.transfer_job = job
    once(later)
    assert c.chain_state is not None and c.chain_state.phase == "held"
    t = TransferFrame(None)
    t.chain_state = c.chain_state
    t.transfer_job = job
    t.games = [(9, None, None), (7, None, None)]
    t.transfer_step()
    go(later)
    assert t.halves == [("give", PAYER)]                    # the waiting chain counts for nobody: it goes on


# ---------------------------------------------------------------- a private message's wait
def logged_out(profile: str, held: str | None) -> SimpleNamespace:
    """The bot of a game whose `wait` has its character out; held: over, and waiting for the account."""
    return SimpleNamespace(profile_key=profile, waiting_until=1.0, account_held=held)


class Waits:
    """The main window with these games, some of them logged out by a `wait`."""

    def __init__(self, bots: dict[int, SimpleNamespace], *games: tuple[int, str | None]) -> None:
        self.bots = bots
        self.games = [(pid, None, "") for pid in bots] + [(pid, name, "") for pid, name in games]
        self.runs: dict[int, Any] = {pid: SimpleNamespace(profile=b.profile_key, title="Caves")
                                     for pid, b in bots.items()}
        self.said: list[str] = []
        self.clock = Clock()

    def refresh_games(self) -> None: ...

    def waiting_bot(self, pid: int | None) -> Any:
        return self.bots.get(pid or 0)

    def say(self, text: str, run: Any = None, event: bool = False) -> None:
        self.said.append(text)

    def sync_pause(self) -> None: ...

    def is_paused(self, pid: int | None) -> bool:
        return False


def test_a_wait_that_waits_for_its_account_holds_none() -> None:
    # (two of them, or one and a chain, would wait for each other for ever)
    f = Waits({7: logged_out(A, None)})
    assert runs_part.account_user(f, CARL) == "Hero - S1"          # logged out for a while: it counts
    f = Waits({7: logged_out(A, "x"), 8: logged_out(B, "x")})
    assert runs_part.account_user(f, CARL) is None
    assert runs_part.game_login_wait(f, 9, CARL) is None


def test_the_window_says_why_a_wait_may_not_log_back_in() -> None:
    f = Waits({7: logged_out(A, None)}, (8, CARL))
    assert talk_part.TalkMixin.account_wait_for(cast(Any, f), 7, A) == ("Carl - S1 is using the same account",)
    del f.games[1]
    assert talk_part.TalkMixin.account_wait_for(cast(Any, f), 7, A) == ("",)


def test_log_back_in_now_says_why_the_character_stays_out() -> None:
    f = Waits({7: logged_out(A, "Carl - S1 is using the same account")})
    runs_part.RunsMixin.toggle_pause(cast(Any, f), 7)
    assert f.said == ["Still waiting to log back in: Carl - S1 is using the same account"]
    row = games_part.GamesMixin.game_row(cast(Any, f), (7, None, ""))
    assert row[2] == "Logged out: waiting for its account to be free"


def test_stop_ends_a_wait_with_no_run_that_waits_for_its_account() -> None:
    # (no time limit on it, and no run of its own for Stop to end)
    idle, other = logged_out(A, "x"), logged_out(B, "x")
    idle.stop_event, other.stop_event = threading.Event(), threading.Event()
    f = Waits({7: idle, 8: other})
    del f.runs[7], f.runs[8]
    assert runs_part.stoppable(f, 7) and not runs_part.stoppable(f, 9)
    runs_part.RunsMixin.stop(cast(Any, f), 7)
    assert idle.stop_event.is_set() and not other.stop_event.is_set()
    assert runs_part.end_idle_waits(f) and other.stop_event.is_set()            # Stop every bot: all of them


def test_the_stop_button_works_once_a_wait_waits_for_its_account() -> None:
    f = Waits({7: logged_out(A, "x")})
    del f.runs[7]
    enabled: list[bool] = []
    f.selected_pid = lambda: 7                                          # type: ignore[attr-defined]
    f.pause_btn = SimpleNamespace(GetLabel=lambda: "", SetLabel=lambda s: None, Enable=lambda on: None)  # type: ignore[attr-defined]
    f.stop_btn = SimpleNamespace(Enable=enabled.append)                 # type: ignore[attr-defined]
    runs_part.RunsMixin.sync_pause(cast(Any, f))
    assert enabled == [True]


def test_stop_leaves_a_timed_wait_with_no_run_as_before() -> None:
    idle = logged_out(A, None)
    idle.stop_event = threading.Event()
    f = Waits({7: idle})
    del f.runs[7]
    assert not runs_part.stoppable(f, 7) and not runs_part.end_idle_waits(f)
    assert not idle.stop_event.is_set()


def test_log_back_in_now_while_the_login_is_under_way_says_so() -> None:
    f = Waits({7: logged_out(A, None)})                       # the account free again: it is logging in
    runs_part.RunsMixin.toggle_pause(cast(Any, f), 7)
    assert f.said == ["Logging back in now."]


# ---------------------------------------------------------------- a run carried on
class Carry:
    """What carry_one and carry_tick read of the main window."""
    destroyed = False

    def __init__(self, *games: tuple[int, str | None], queue: tuple[str, ...] = (A,)) -> None:
        self.clock = Clock()
        self.games = [(pid, name, "") for pid, name in games]
        self.runs: dict[int, Any] = {}
        self.said: list[str] = []
        self.opened: list[str] = []
        self.started: list[str] = []
        self.carry_queue = [(key, {"item": "plan:Night"}, ("plan", "Night"), self.clock.time()) for key in queue]
        self.carry_timer = None

    def refresh_games(self) -> None: ...

    def say(self, text: str, run: Any = None, event: bool = False) -> None:
        self.said.append(text)

    def item_label(self, item: tuple[str, str]) -> str:
        return item[1]

    def automatic_login_window(self, key: str, ours_only: bool = False) -> tuple[int | None, str]:
        self.opened.append(key)
        pid = next((g[0] for g in self.games if g[1] == key or not g[1]), None)
        return pid, "" if pid is not None else "opening a game"

    def start(self, pid: int, item: tuple[str, str], **kw: Any) -> str:
        self.started.append(kw["profile"])
        self.runs[pid] = SimpleNamespace(profile=kw["profile"], title=item[1])
        return "started"


for name in ("carry_one", "carry_tick", "cancel_carry_on", "_account_wait"):
    setattr(Carry, name, getattr(carryon.CarryOnMixin, name))


def test_a_run_carried_on_waits_for_the_account_and_says_so_once() -> None:
    w = Carry((8, CARL), (9, None))
    w.carry_tick()
    assert w.started == [] and w.opened == []                   # no game is opened, nothing logged in
    assert w.said == ["Night for Hero - S1 is waiting: Carl - S1 is using the same account"]
    w.clock.advance(carryon.CARRY_MOST + 60)                    # longer than a game is waited for
    w.carry_tick()
    assert len(w.carry_queue) == 1 and len(w.said) == 1
    del w.games[0]
    w.carry_tick()
    assert w.started == [A] and w.carry_queue == [] and w.carry_held == {}


COULD_NOT = "Couldn't carry on Night for Hero - S1: Carl - S1 is using the same account"
KEPT = COULD_NOT + ". Its place is kept: Uncle Farmer offers it again at its next start today."


def held_for_the_whole_wait(row: dict[str, Any] | None = None, item: tuple[str, str] = ("plan", "Night")) -> Carry:
    """A's run waits for the account Carl has, for as long as it may."""
    w = Carry((8, CARL))
    if row is not None:
        w.carry_queue = [(A, row, item, w.clock.time())]
    w.carry_tick()
    w.clock.advance(runs_part.ACCOUNT_MOST)
    w.carry_tick()
    assert w.carry_queue == [] and w.carry_held == {}
    return w


def offered() -> list[str]:
    """What the next start of Uncle Farmer would offer to carry on."""
    return [key for key, _row in resume.pending()]


def test_given_up_after_a_quarter_of_an_hour_of_account_in_use_it_keeps_its_place() -> None:
    resume.save(A, {"item": "plan:Night", "text": "x", "minutes": 12.0})
    w = held_for_the_whole_wait()
    assert w.said[-1] == KEPT and offered() == [A]
    assert (resume.get(A) or {})["minutes"] == 12.0                # the place as it was saved


def test_a_run_lost_before_its_first_save_gets_its_place_written() -> None:
    w = held_for_the_whole_wait({"item": "plan:Night", "text": "x", "start": [5121, 3, 4, None]})
    assert w.said[-1] == KEPT and offered() == [A]
    assert (resume.get(A) or {})["start"] == [5121, 3, 4, None]


def test_a_place_another_run_wrote_since_is_left_as_it_is() -> None:
    other = {"item": "plan:Caves", "text": "y", "saved": 200.0}
    resume.save(A, dict(other))
    w = held_for_the_whole_wait({"item": "plan:Night", "text": "x", "saved": 100.0})
    assert w.said[-1] == COULD_NOT                                 # (nothing of Night is kept: nothing promised)
    assert {k: (resume.get(A) or {})[k] for k in other} == other


def test_a_place_of_an_earlier_game_day_is_not_promised(monkeypatch: pytest.MonkeyPatch) -> None:
    resume.save(A, {"item": "plan:Night", "text": "x", "day": "2000-01-01"})
    assert held_for_the_whole_wait().said[-1] == COULD_NOT


def test_a_chain_s_gathering_keeps_no_place() -> None:
    resume.save(A, {"item": "plan:Night", "text": "x"})
    w = held_for_the_whole_wait({}, chain.GATHERING)
    assert w.said[-1].endswith("is using the same account") and resume.get(A) is None


def test_given_up_for_want_of_a_game_it_is_forgotten_as_before() -> None:
    resume.save(A, {"item": "plan:Night", "text": "x"})
    w = Carry((8, None), (9, None))
    w.automatic_login_window = lambda key, ours_only=False: (None, "opening a game")   # type: ignore[method-assign]
    w.carry_tick()
    w.clock.advance(carryon.CARRY_MOST)
    w.carry_tick()
    assert w.carry_queue == [] and resume.get(A) is None


def test_a_lost_run_never_takes_up_another_plan_s_kept_place() -> None:
    resume.save(A, {"item": "plan:Night", "text": "x", "minutes": 12.0, "start": [5121, 3, 4, None]})
    lost = SimpleNamespace(text="farm", before_places={}, resume_row=None, bot=None)
    row = carryon._row_of(lost, A, ("plan", "Caves"))              # type: ignore[arg-type]
    assert row == {"item": "plan:Caves", "text": resume.fingerprint("farm")}
    row = carryon._row_of(lost, A, ("plan", "Night"))              # type: ignore[arg-type]
    assert row["minutes"] == 12.0


def test_once_the_account_is_free_its_game_has_the_usual_time() -> None:
    w = Carry((8, CARL))
    w.carry_tick()
    w.clock.advance(600.0)
    w.carry_tick()
    del w.games[0]                              # free, but its game is only being opened
    w.clock.advance(1.0)
    w.carry_tick()
    assert len(w.carry_queue) == 1 and w.carry_queue[0][3] == w.clock.time() - 1.0


def test_two_runs_of_one_account_waiting_to_carry_on_start_one_after_the_other() -> None:
    w = Carry((9, None), (10, None), queue=(A, CARL))
    w.carry_tick()
    assert w.started == [A]                     # the second waits for the first, never both at once
    assert [row[0] for row in w.carry_queue] == [CARL]
    assert w.said == ["Night for Carl - S1 is waiting: Hero - S1 is using the same account"]


def test_a_chain_waiting_for_its_lost_game_holds_nothing_itself() -> None:
    # (its row is counted with the runs waiting to carry on: else one asked for before it would wait for
    # the chain, and the chain's row for that one)
    w = Carry((9, None), queue=(CARL, A))
    w.chain_state = SimpleNamespace(current=SimpleNamespace(profile=A), phase="", waiting=1.0)  # type: ignore[attr-defined]
    w.carry_tick()
    assert w.started == [CARL]


def test_stop_every_bot_forgets_a_wait_for_the_account() -> None:
    w = Carry((8, CARL))
    w.carry_tick()
    assert w.cancel_carry_on() and w.carry_queue == [] and w.carry_held == {}


def test_a_run_carried_on_through_a_server_outage_waits_for_the_account_too(monkeypatch: pytest.MonkeyPatch) -> None:
    run, lines, waits = carried_on(monkeypatch, ["the server doesn't answer"] * 3)
    run.profile = A
    taken = iter([True, True, False])

    def ours() -> bool:
        return next(taken, False)
    monkeypatch.setattr(run, "_ours_has_it", ours)
    tries: list[str] = []
    real = run._login_once

    def once_(link: object, agent: int) -> None:
        tries.append("login")
        real(link, agent)                                   # type: ignore[arg-type]
    monkeypatch.setattr(run, "_login_once", once_)
    run._login_saved_character(ReconnectLink(), R.AGENT_LOGIN)          # type: ignore[arg-type]
    # the first try finds no server; while another of our games has the account, no login is made
    assert len(tries) == 1 + 2 + 1 and len(waits) == 5
    assert sum("is played in another game on this PC" in line for line in lines) == 2


def test_a_run_carried_on_that_finds_the_account_taken_for_long_is_opened_again(
        monkeypatch: pytest.MonkeyPatch) -> None:
    run, _lines, _waits = carried_on(monkeypatch, ["the server doesn't answer"])
    run.profile = A
    monkeypatch.setattr(run, "_ours_has_it", lambda: True)
    away = R.restarts.Outage.MOST
    with pytest.raises(Stopped, match="another game on this PC"):
        run._login_saved_character(ReconnectLink(), R.AGENT_LOGIN)      # type: ignore[arg-type]
    assert away and run.login_refused                   # (6 hours of it: the game isn't opened again)
