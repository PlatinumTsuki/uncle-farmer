# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
# White-box tests: the window's transfer methods on a stand-in frame (no wx window), then the dialog.
"""Tools, Arnebia transfer, driven by the main window (gui/mainparts/transfer.py): the payer's half,
the main character's half, each after logging the other one out; going on at a half's end, stopping
with Stop, a lost game, a failure or halves that do nothing; saying what came of it at the end - and
the transfer's game kept to the transfer. Then the window (gui/transfer.py)."""

from __future__ import annotations

import threading
from typing import Any

import pytest
from conftest import Clock

from unclefarmer import settings
from unclefarmer.engine import transfer
from unclefarmer.gui.mainparts import runs as runs_part
from unclefarmer.gui.mainparts import transfer as part

PAYER, MAIN = "Hero\x1fS1\x1f100", "Bob\x1fS1\x1f200"
PAIR = transfer.pair_key(PAYER, MAIN)
OTHER_SERVER = "Bob\x1fS2\x1f200"


class FakeRun:
    def __init__(self, pid: int, profile: str, side: str) -> None:
        self.pid, self.profile, self.side = pid, profile, side
        self.stop_event = threading.Event()
        self.ended_by_itself = True
        self.game_lost = False
        self.failed = False
        self.in_transfer = True
        self.transfer_job: Any = None                     # set by the frame when it starts the half

    def stop(self) -> None:
        self.stop_event.set()


class Frame:
    """Just what the transfer methods use."""
    destroyed = False
    transfer_starting = False

    def __init__(self, showing: str | None) -> None:
        self.games: list[tuple[int, str | None, Any]] = [(7, showing, None)]
        self.in_game: tuple[bool, str | None] | None = None   # the game's own answer, when set
        self.runs: dict[int, FakeRun] = {}
        self.said: list[str] = []
        self.halves: list[tuple[str, str]] = []
        self.logged_out: list[str] = []
        self.transfer_job: part.Job | None = None
        self.transfer_timer = None
        self.clock = Clock()
        self.chain_busy = False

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

    def Bind(self, *a: Any, **k: Any) -> None:
        pass

    def chain_owns(self, pid: int | None, profile: str | None = None) -> bool:
        return self.chain_busy

    def transfer_start_half(self, job: part.Job, side: str, key: str) -> None:
        self.halves.append((side, key))
        self.runs[job.pid] = FakeRun(job.pid, key, side)
        self.runs[job.pid].transfer_job = job
        self.games = [(job.pid, key, None)]

    def transfer_log_out(self, job: part.Job, key: str) -> None:
        self.logged_out.append(key)
        self.games = [(job.pid, None, None)]          # at the login screen once its answer comes


for name in ("start_transfer", "cancel_transfer", "transfer_later", "transfer_step", "transfer_logged_out",
             "transfer_run_ended", "transfer_tick", "transfer_over", "transfer_owns", "transfer_active",
             "transfer_hold"):
    setattr(Frame, name, getattr(part.TransferMixin, name))


@pytest.fixture(autouse=True)
def later(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    put_off: list[Any] = []
    monkeypatch.setattr(part.wx, "CallLater", lambda ms, fn, *a: put_off.append(fn))
    monkeypatch.setattr(part.wx, "CallAfter", lambda fn, *a: put_off.append(fn))
    monkeypatch.setattr(part.wx, "Timer", lambda owner: type("T", (), {"Start": lambda s, ms: None,
                                                                         "Stop": lambda s: None})())
    monkeypatch.setattr(settings, "is_profile_of", lambda game, key: game == key)
    monkeypatch.setattr(settings, "profile_display", lambda key: key.split("\x1f")[0])
    transfer.save_settings({**transfer.DEFAULTS, "payer": PAYER, "receiver": MAIN})
    return put_off


def go(put_off: list[Any]) -> None:
    for _round in range(20):
        if not put_off:
            return
        put_off.pop(0)()


def ended(f: Frame, later: list[Any], st: transfer.State | None = None, **flags: Any) -> None:
    """The half going ends, after doing what st says it did."""
    if st is not None:
        transfer.save_state(PAIR, st)
    run = f.runs.pop(7)
    for k, v in flags.items():
        setattr(run, k, v)
    f.transfer_run_ended(run)
    go(later)


def test_nothing_set_up_says_so() -> None:
    transfer.save_settings(transfer.DEFAULTS)
    f = Frame(PAYER)
    assert "Set the arnebia transfer up first" in f.start_transfer()
    assert f.transfer_job is None


def test_it_refuses_to_start_between_two_servers(later: list[Any]) -> None:
    transfer.save_settings({**transfer.DEFAULTS, "payer": PAYER, "receiver": OTHER_SERVER})   # (saved before)
    f = Frame(PAYER)
    why = f.start_transfer()
    go(later)
    assert "two different servers, which don't share the Soul Storehouse" in why
    assert f.transfer_job is None and f.halves == [] and f.logged_out == []


def test_it_starts_when_one_server_isn_t_known(later: list[Any]) -> None:
    transfer.save_settings({**transfer.DEFAULTS, "payer": "Hero\x1f100", "receiver": OTHER_SERVER})
    f = Frame("Hero\x1f100")
    f.start_transfer()
    go(later)
    assert f.halves == [("give", "Hero\x1f100")]


def test_the_payer_goes_first_then_the_main_character_after_logging_the_payer_out(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    assert f.halves == [("give", PAYER)]
    ended(f, later, transfer.State(stored=[717150, 717151], spent=60000))
    assert f.logged_out == [PAYER] and f.halves == [("give", PAYER)]
    f.transfer_logged_out(f.transfer_job, None)
    go(later)
    assert f.halves == [("give", PAYER), ("take", MAIN)]
    ended(f, later, transfer.State(spent=60000, received=40000, pieces=2, laps=1))
    assert f.logged_out == [PAYER, MAIN]


def test_a_game_showing_the_wrong_character_logs_it_out_first(later: list[Any]) -> None:
    f = Frame(MAIN)
    f.start_transfer()
    go(later)
    assert f.logged_out == [MAIN] and f.halves == []
    f.transfer_logged_out(f.transfer_job, "the setting menu didn't open")
    assert f.transfer_job is None and "logging out didn't work" in f.said[-1]


def test_at_the_login_screen_the_half_starts_and_logs_its_character_in(later: list[Any]) -> None:
    f = Frame(None)
    f.start_transfer()
    go(later)
    assert f.halves == [("give", PAYER)] and f.logged_out == []


def test_stop_ends_the_transfer_and_start_carries_on(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    run = f.runs[7]
    run.stop()
    ended(f, later, ended_by_itself=False)
    assert f.transfer_job is None and "Start carries on" in f.said[-1]


def test_a_lost_game_stops_the_transfer(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    ended(f, later, game_lost=True, failed=True, ended_by_itself=False)
    assert f.transfer_job is None and "the game was lost" in f.said[-1]


def test_a_failed_half_stops_with_its_reason(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    ended(f, later, transfer.State(bought=[1], note="the Forger's menu didn't open"), failed=True,
          ended_by_itself=False)
    assert f.transfer_job is None and "the Forger's menu didn't open" in f.said[-1]


def test_a_half_that_ends_the_transfer_says_what_came_of_it(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    ended(f, later, transfer.State(spent=200000, received=120000, pieces=4, laps=2, over=True,
                                   note="the payer can't pay for more"))
    assert f.transfer_job is None
    last = f.said[-1]
    assert "is over" in last and "200,000" in last and "120,000" in last and "60%" in last and "80,000" in last


def test_two_halves_that_do_nothing_stop_it(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    ended(f, later)                                   # nothing changed
    assert f.transfer_job is not None and len(f.halves) == 2
    ended(f, later)
    assert f.transfer_job is None and "did nothing" in f.said[-1]


def test_changing_the_characters_meanwhile_stops_it(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    transfer.save_settings({**transfer.load_settings(), "receiver": "Ann\x1fS1\x1f300"})
    ended(f, later, transfer.State(stored=[1], spent=1))
    assert f.transfer_job is None and "characters were changed" in f.said[-1]


def test_a_finished_transfer_can_be_started_again(later: list[Any]) -> None:
    transfer.save_state(PAIR, transfer.State(over=True, note="the payer can't pay for more", spent=5))
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    assert f.halves == [("give", PAYER)] and not transfer.load_state(PAIR).over


def test_the_payer_waits_for_the_merchant_without_logging_anyone_out(later: list[Any]) -> None:
    import time
    transfer.save_state(PAIR, transfer.State(resume_at=time.time() + 600, waits=1, note="merchant"))
    f = Frame(MAIN)
    f.start_transfer()
    go(later)
    assert f.halves == [] and f.logged_out == [] and "going on at" in f.said[-1]
    assert f.transfer_job is not None and f.transfer_job.phase == "waiting"
    transfer.save_state(PAIR, transfer.State(resume_at=time.time() - 1, waits=1))
    f.transfer_step()
    assert f.logged_out == [MAIN]                     # the wait is over: the payer's half comes


def test_the_main_character_doesn_t_wait_for_the_merchant(later: list[Any]) -> None:
    import time
    transfer.save_state(PAIR, transfer.State(resume_at=time.time() + 600, stored=[5]))
    f = Frame(MAIN)
    f.start_transfer()
    go(later)
    assert f.halves == [("take", MAIN)]


def test_the_transfer_s_game_is_its_own(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    assert runs_part.chain_owns(f, 7) and not runs_part.chain_owns(f, 8)
    f.transfer_starting = True
    assert not runs_part.chain_owns(f, 7)             # its own halves start there


def test_it_doesn_t_start_in_a_game_that_is_busy(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.runs[7] = FakeRun(7, PAYER, "x")
    assert "Stop the bot first" in f.start_transfer()
    f.runs.clear()
    f.chain_busy = True
    assert "character chain" in f.start_transfer()


def test_a_half_that_never_starts_is_given_up(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    f.runs.clear()                                    # its run vanished without an end
    f.clock.now += part.START_MOST + 1
    f.transfer_tick()
    assert f.transfer_job is None and "never started" in f.said[-1]


# ---------------------------------------------------------------- the window
def test_where_the_craftsmen_are_reads_back() -> None:
    from unclefarmer.gui import transfer as window
    assert window.place_of("city") == (0, "") and window.place_of("gang") == (1, "")
    assert window.place_of("gang:Wolves") == (2, "Wolves") and window.place_of("gang:") == (0, "")
    assert window.place_value(2, " Wolves ") == "gang:Wolves" and window.place_value(2, "") == "city"
    assert window.place_value(1, "x") == "gang"


def test_the_state_reads_in_a_few_lines() -> None:
    from unclefarmer.gui import transfer as window
    assert window.state_text(transfer.State()) == "Nothing in hand."
    text = window.state_text(transfer.State(stored=[1, 2], spent=100000, received=55000, pieces=4, laps=2,
                                            note="the Soul Storehouse is full"))
    assert "2 in the Soul Storehouse" in text and "55%" in text and "the Soul Storehouse is full" in text


def _profiles(email_main: str = "me@example.com") -> None:
    p = settings.load_profile(PAYER)
    p.update(login_email="me@example.com", scan={"class": "Witcher", "level": 85})
    settings.save_profile(PAYER, p)
    q = settings.load_profile(MAIN)
    q.update(login_email=email_main, scan={"class": "Priest", "level": 100})
    settings.save_profile(MAIN, q)


def test_the_window_saves_the_transfer_and_names_the_best_piece(monkeypatch: pytest.MonkeyPatch) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import transfer as window
    app = wx.GetApp() or wx.App(False)
    _profiles()
    host = wx.Frame(None)
    try:
        d = window.TransferDialog(host, [PAYER, MAIN])
        d.payer.SetSelection(0)
        d.receiver.SetSelection(1)
        d.refresh()
        assert "Scepter of Bones" in d.piece.GetString(0)
        assert all("witcher" in g.classes for g in d.pieces)
        assert "%" in d.each.GetValue()
        assert d.save()
        cfg = transfer.load_settings()
        assert cfg["payer"] == PAYER and cfg["receiver"] == MAIN and cfg["gear"] == 0
        d.piece.SetSelection(1 + next(i for i, g in enumerate(d.pieces) if g.name == "Ivy Scepter"))
        d.payer_where.SetSelection(2)
        d.payer_gang.SetValue("Wolves")
        assert d.save()
        cfg = transfer.load_settings()
        assert cfg["gear"] == 8318 and cfg["payer_where"] == "gang:Wolves"
        d.Destroy()
    finally:
        host.Destroy()
        del app


@pytest.mark.parametrize("payer_i, main_i, email, gang, expect", [
    (0, 0, "me@example.com", "x", "two characters"),
    (0, 1, "other@example.com", "x", "same account"),
    (0, 1, "me@example.com", "", "gang's name"),
])
def test_the_window_refuses_settings_that_can_t_run(monkeypatch: pytest.MonkeyPatch, payer_i: int, main_i: int,
                                                    email: str, gang: str, expect: str) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import transfer as window
    app = wx.GetApp() or wx.App(False)
    _profiles(email)
    shown: list[str] = []
    monkeypatch.setattr(window, "error", lambda parent, text: shown.append(text))
    host = wx.Frame(None)
    try:
        d = window.TransferDialog(host, [PAYER, MAIN])
        d.payer.SetSelection(payer_i)
        d.receiver.SetSelection(main_i)
        d.refresh()
        d.receiver_where.SetSelection(2)
        d.receiver_gang.SetValue(gang)
        assert not d.save()
        assert shown and expect in shown[0]
        d.Destroy()
    finally:
        host.Destroy()
        del app


def test_the_window_refuses_two_characters_of_different_servers(monkeypatch: pytest.MonkeyPatch) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import transfer as window
    app = wx.GetApp() or wx.App(False)
    _profiles()
    q = settings.load_profile(OTHER_SERVER)
    q.update(login_email="me@example.com", scan={"class": "Priest", "level": 100})
    settings.save_profile(OTHER_SERVER, q)
    shown: list[str] = []
    monkeypatch.setattr(window, "error", lambda parent, text: shown.append(text))
    host = wx.Frame(None)
    try:
        d = window.TransferDialog(host, [PAYER, OTHER_SERVER])
        d.payer.SetSelection(0)
        d.receiver.SetSelection(1)
        d.refresh()
        assert not d.save()
        assert shown and "two different servers" in shown[0]
        assert transfer.load_settings()["receiver"] == MAIN       # nothing was saved over what was there
        d.Destroy()
    finally:
        host.Destroy()
        del app


def test_waiting_for_the_merchant_is_never_counted_as_doing_nothing(later: list[Any]) -> None:
    import time
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    for n in (1, 2, 3):
        ended(f, later, transfer.State(waits=n, resume_at=time.time() + 600, note="merchant"))
        assert f.transfer_job is not None and f.transfer_job.phase == "waiting"    # still going, waiting
        transfer.save_state(PAIR, transfer.State(waits=n, resume_at=time.time() - 1))   # the half hour is over
        f.transfer_step()
        assert len(f.halves) == n + 1                     # the payer goes again


def test_the_end_of_another_transfer_s_half_is_ignored(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    old = FakeRun(7, PAYER, "give")
    old.transfer_job = object()                           # a half of a transfer stopped since
    old.stop()
    f.transfer_run_ended(old)
    assert f.transfer_job is not None


def test_a_failure_says_the_run_s_own_reason_when_the_state_has_none(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    run = f.runs.pop(7)
    run.failed, run.ended_by_itself = True, False
    f.transfer_run_ended(run, "the merchant's menu didn't open")
    assert f.transfer_job is None and "the merchant's menu didn't open" in f.said[-1]


def test_stop_has_something_to_stop_between_two_halves(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    f.runs.clear()                                        # between the halves
    assert runs_part.stoppable(f, 7) and not runs_part.stoppable(f, 8)
    assert "arnebia transfer" in runs_part.owner_note(f, 7)
    assert "arnebia transfer" in runs_part.owner_note(f, 7, remote=True)


def test_a_half_s_results_are_the_transfer_s_not_farming() -> None:
    from unclefarmer.engine.runner import Run
    run = Run(part.TEXT["give"], "Arnebia transfer", 7, lambda *a: None, lambda *a: None)
    run.kind = "tool"
    assert run._tool() == "transfer"
    plain = Run("end_at here\nmarket search\n", "Market", 7, lambda *a: None, lambda *a: None)
    plain.kind = "errand"
    assert plain._tool() == "market"


def test_the_window_can_t_restart_the_totals_while_the_transfer_goes() -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import transfer as window
    app = wx.GetApp() or wx.App(False)
    _profiles()
    host = wx.Frame(None)
    try:
        d = window.TransferDialog(host, [PAYER, MAIN], busy=True)
        labels = {c.GetLabel(): c.IsEnabled() for c in d.GetChildren() if isinstance(c, wx.Button)}
        assert labels["Start the totals &again"] is False and labels["S&tart the transfer"] is False
        d.Destroy()
    finally:
        host.Destroy()
        del app


def test_another_payer_keeps_the_piece_chosen_when_it_can_use_it() -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import transfer as window
    app = wx.GetApp() or wx.App(False)
    _profiles()
    host = wx.Frame(None)
    try:
        d = window.TransferDialog(host, [PAYER, MAIN])
        d.payer.SetSelection(0)
        d.refresh()
        at = 1 + next(i for i, g in enumerate(d.pieces) if g.name == "Ivy Scepter")
        d.piece.SetSelection(at)
        d.refresh()
        assert d.piece.GetSelection() == at
        d.Destroy()
    finally:
        host.Destroy()
        del app


def test_the_next_character_comes_half_a_second_after_the_last_one_left(later: list[Any],
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """Measured in the game: the next character can log in as soon as the last one has left the game,
    with no wait for the game's connection (Switch account to the next one in about 2 s)."""
    waits: list[int] = []
    monkeypatch.setattr(part.wx, "CallLater", lambda ms, fn, *a: (waits.append(ms), later.append(fn)))
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    ended(f, later, transfer.State(stored=[717150], spent=60000))
    f.transfer_logged_out(f.transfer_job, None)
    go(later)
    assert f.halves == [("give", PAYER), ("take", MAIN)]
    assert waits == [part.NEXT_MS, part.NEXT_MS] and part.NEXT_MS <= 500


def test_logging_out_doesn_t_wait_for_the_game_s_connection_to_close() -> None:
    import inspect
    assert "gone_world" not in inspect.getsource(part) and "noworld" not in inspect.getsource(part)


# ---------------------------------------------------------------- the game itself decides, not the list's rows
def test_a_row_still_naming_the_character_that_left_is_not_logged_out_again(later: list[Any]) -> None:
    """Seen live: half a second after Switch account the window's row still said the main character
    (a reading kept for the screen); the transfer logged it out again at the login screen."""
    f = Frame(MAIN)                                   # the row says the main character...
    f.in_game = (True, None)                          # ...the game itself: nobody in
    f.start_transfer()
    go(later)
    assert f.logged_out == [] and f.halves == [("give", PAYER)]


def test_a_row_saying_nobody_while_a_character_is_in_logs_it_out(later: list[Any]) -> None:
    f = Frame(None)
    f.in_game = (True, MAIN)
    f.start_transfer()
    go(later)
    assert f.logged_out == [MAIN] and f.halves == []


def test_a_game_that_doesn_t_answer_is_read_again_never_logged_out(later: list[Any]) -> None:
    f = Frame(MAIN)
    f.in_game = (False, None)
    f.start_transfer()
    go(later)
    assert f.logged_out == [] and f.halves == [] and f.transfer_job is None
    assert sum(1 for s in f.said if "isn't running any more" in s) == 1     # after MISSING_MOST readings
