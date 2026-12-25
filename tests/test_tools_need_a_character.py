"""The Tools that act in the game wait for a logged-in character: a job started at the login screen
would log in whichever character the Games list last named there, or stop at once. The Construction
scanner still opens for its last report, and a Market window's jobs run on its own game."""

from __future__ import annotations

from typing import Any

import pytest

wx = pytest.importorskip("wx")

from unclefarmer import settings  # noqa: E402
from unclefarmer.gui import chores as chores_gui, main  # noqa: E402
from unclefarmer.gui.mainparts import editing, runs as runs_part  # noqa: E402

from conftest import Clock, returning  # noqa: E402

LOGGED_IN = {"self": {"name": "Hero", "id": 7}, "map": {"name": "tulip city"}}
HERO = settings.character_profile("Hero", 7, "S1")
BOBK = settings.character_profile("Bob", 9, "S1")
LOGIN_SCREEN = None                       # what a game at the login screen reads as


class FakeRun:
    made: list["FakeRun"] = []

    def __init__(self, text: str, title: str, pid: int, *_args: Any, **kwargs: Any) -> None:
        self.text, self.title, self.pid, self.walk = text, title, pid, kwargs.get("walk", False)
        self.profile: str | None = None
        self.started = False
        FakeRun.made.append(self)

    def start(self) -> None:
        self.started = True


class Frame:
    """Just what run_errand reads: the selected game, each game's reading and listed name."""

    def __init__(self, selected: int | None, reads: dict[int, Any], names: dict[int, str]) -> None:
        self.clock = Clock()
        self.selected, self.reads, self.names = selected, reads, names
        self.runs: dict[int, Any] = {}
        self.last_line: dict[int, str] = {}
        self.said: list[str] = []

    def selected_pid(self) -> int | None:
        return self.selected

    def snapshot(self, pid: int | None = None) -> Any:
        return self.reads.get(pid if pid is not None else self.selected or -1)

    def character(self, pid: int) -> str | None:
        return self.names.get(pid)

    def say(self, text: str) -> None:
        self.said.append(text)

    def on_log(self, *_args: Any) -> None: ...
    def on_done(self, *_args: Any) -> None: ...
    def locate(self, *_args: Any) -> None: ...
    def last_seen(self, *_args: Any) -> None: ...
    def label_games(self) -> None: ...
    def update_buttons(self) -> None: ...


@pytest.fixture(autouse=True)
def fake_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeRun.made = []
    monkeypatch.setattr(runs_part, "Run", FakeRun)


def errand(frame: Frame, text: str = "restock\n", **kw: Any) -> bool:
    started = runs_part.RunsMixin.run_errand(frame, text, "Restocking supplies", **kw)  # type: ignore[arg-type]
    assert started == bool(FakeRun.made)          # True exactly when a job started (the Market window reads it)
    return started


def test_a_tool_at_the_login_screen_starts_nothing() -> None:
    # the Games list still names the character that was logged in before Switch account
    f = Frame(1, {1: LOGIN_SCREEN}, {1: HERO})
    errand(f)
    assert FakeRun.made == [] and f.runs == {}
    assert f.said == ["Log in to the character in the game first."]


def test_a_tool_with_a_logged_in_character_starts_its_job() -> None:
    f = Frame(1, {1: LOGGED_IN}, {1: HERO})
    errand(f)
    [run] = FakeRun.made
    assert run.started and run.pid == 1 and run.profile == HERO and f.runs == {1: run}


def test_no_game_and_a_busy_game_still_say_so() -> None:
    f = Frame(None, {}, {})
    errand(f)
    assert f.said == ["No game with the agent is running."]
    busy = Frame(1, {1: LOGGED_IN}, {1: HERO})
    busy.runs[1] = object()
    errand(busy)
    assert busy.said == ["Stop the bot first."] and FakeRun.made == []


def test_a_market_job_runs_on_its_window_s_game_not_the_selected_one() -> None:
    f = Frame(1, {1: LOGGED_IN, 2: {"self": {"name": "Bob", "id": 9}}}, {1: HERO, 2: BOBK})
    errand(f, "market search\n", pid=2)
    [run] = FakeRun.made
    assert run.pid == 2 and run.profile == BOBK


def test_a_market_job_waits_for_its_own_game_s_character() -> None:
    f = Frame(1, {1: LOGGED_IN, 2: LOGIN_SCREEN}, {1: HERO, 2: BOBK})
    errand(f, "market search\n", pid=2)
    assert FakeRun.made == [] and f.said == ["Log in to the character in the game first."]


BOB = {"self": {"name": "Bob", "id": 9}, "map": {"name": "tulip city"}}


def test_a_tool_starts_for_the_character_its_window_was_opened_for() -> None:
    f = Frame(1, {1: LOGGED_IN}, {1: HERO})
    errand(f, "clean_bag\n", pid=1, expect=HERO)
    [run] = FakeRun.made
    assert run.pid == 1 and run.profile == HERO


def test_another_character_in_the_game_meanwhile_starts_nothing() -> None:
    # Clean the bag showed Hero's list; Switch account brought Bob in while the question was open
    f = Frame(1, {1: BOB}, {1: HERO})
    errand(f, "clean_bag\n", pid=1, expect=HERO)
    assert FakeRun.made == []
    assert f.said == ["Hero - S1 isn't logged in on that game any more - nothing was started."]


def test_the_window_s_game_closed_meanwhile_starts_nothing_on_the_selected_one() -> None:
    f = Frame(2, {2: LOGGED_IN}, {2: HERO})     # game 1 is gone: the list selected game 2
    errand(f, "clean_bag\n", pid=1, expect=HERO)
    assert FakeRun.made == []


@pytest.mark.parametrize("kw,into", [({}, False), ({"walk": True, "into_zones": True}, True)])
def test_only_the_walk_to_window_s_run_may_walk_into_zones(kw: dict[str, Any], into: bool) -> None:
    f = Frame(1, {1: LOGGED_IN}, {1: HERO})
    errand(f, "go 5242 at 48,92\n", **kw)
    [run] = FakeRun.made
    assert run.walk_into_zones is into          # type: ignore[attr-defined]


@pytest.mark.parametrize("home", [False, True])
def test_a_message_s_home_run_is_marked(home: bool) -> None:
    f = Frame(1, {1: LOGGED_IN}, {1: HERO})
    assert runs_part.RunsMixin.errand_for(f, 1, "go 5141 at 30,30\n", "Home", None, None,  # type: ignore[arg-type]
                                          home) is None
    [run] = FakeRun.made
    assert run.home_errand is home and run.walk          # type: ignore[attr-defined]


def test_the_walk_to_window_asks_for_it(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import walk

    class Dialog:
        script, title = "go 5242 at 48,92\n", "Walking to the lava"

        def __init__(self, *_args: Any, **_kwargs: Any) -> None: ...

        def __enter__(self) -> "Dialog":
            return self

        def __exit__(self, *_args: Any) -> None: ...

        def ShowModal(self) -> int:
            return wx.ID_OK

    monkeypatch.setattr(walk, "WalkDialog", Dialog)
    monkeypatch.setattr(editing, "active_profile", returning(HERO))
    monkeypatch.setattr(editing.settings, "load_profile", returning(dict[str, Any]()))
    sent: list[dict[str, Any]] = []

    class Win:
        runs: dict[int, Any] = {}
        snapshot = None

        def selected_pid(self) -> int:
            return 3

        def say(self, text: str) -> None: ...

        def run_errand(self, text: str, title: str, **kw: Any) -> None:
            sent.append(kw)

    editing.EditingMixin.walk(Win())  # type: ignore[arg-type]
    assert sent == [{"walk": True, "pid": 3, "expect": HERO, "into_zones": True}]


def test_clean_the_bag_sends_its_job_for_the_character_whose_list_was_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import town
    monkeypatch.setattr(editing, "ask", returning(True))
    monkeypatch.setattr(town, "throw_list", returning([("Wolf Fur", 0)]))
    monkeypatch.setattr(editing.settings, "load_profile", returning(dict[str, Any]()))
    sent: list[tuple[str, dict[str, Any]]] = []

    class Win:
        runs: dict[int, Any] = {}

        def selected_pid(self) -> int:
            return 3

        def selected_profile(self) -> str:
            return HERO

        def snapshot(self, pid: int | None = None) -> Any:
            return LOGGED_IN

        def say(self, text: str) -> None: ...
        def log(self, *_args: Any, **_kw: Any) -> None: ...

        def run_errand(self, text: str, title: str, **kw: Any) -> None:
            sent.append((text, kw))
    editing.EditingMixin.clean_bag_now(Win())  # type: ignore[arg-type]
    assert sent == [("clean_bag\n", {"pid": 3, "expect": HERO})]


REPORT ={"at": "now", "by": "Hero", "rows": [["Magic Cannon", 40.0]]}


@pytest.fixture
def app() -> Any:
    return wx.GetApp() or wx.App(False)


@pytest.mark.parametrize("report,can_act,enabled", [
    (REPORT, False, {"scan": False, "copy": True, "publish": False}),
    (REPORT, True, {"scan": True, "copy": True, "publish": True}),
    (None, False, {"scan": False, "copy": False, "publish": False}),
    (None, True, {"scan": True, "copy": False, "publish": False}),
])
def test_the_construction_scanner_reads_without_a_character_but_scans_only_with_one(
        app: Any, monkeypatch: pytest.MonkeyPatch, report: Any, can_act: bool, enabled: dict[str, bool]) -> None:
    monkeypatch.setattr(chores_gui.constructionscan, "load", lambda: report)
    parent = wx.Frame(None)
    try:
        d = chores_gui.ConstructionScanDialog(parent, can_act, "Hero")
        assert {key: b.IsEnabled() for key, b in d.buttons.items()} == enabled
        assert [box.IsEnabled() for box in d.where.values()] == [can_act] * 3
        d.Destroy()
    finally:
        parent.Destroy()


class ScanFrame:
    def __init__(self, selected: int | None, read: Any, runs: dict[int, Any] | None = None) -> None:
        self.selected, self.read, self.runs = selected, read, dict(runs or {})
        self.errands: list[str] = []

    def selected_pid(self) -> int | None:
        return self.selected

    def selected_profile(self) -> str | None:
        return HERO if self.read else None

    def snapshot(self, pid: int | None = None) -> Any:
        return self.read

    def run_errand(self, text: str, title: str, **_kw: Any) -> None:
        self.errands.append(text)


@pytest.mark.parametrize("selected,read,runs,can_act", [
    (None, None, {}, False),                      # no game: the last report only
    (1, LOGIN_SCREEN, {}, False),                 # the login screen
    (1, LOGGED_IN, {1: object()}, False),         # its bot is running
    (1, LOGGED_IN, {}, True),
])
def test_the_scanner_window_is_told_whether_it_may_scan(monkeypatch: pytest.MonkeyPatch, selected: int | None,
                                                        read: Any, runs: dict[int, Any], can_act: bool) -> None:
    told: list[bool] = []

    class Dialog:
        kinds = "announcement"

        def __init__(self, _parent: Any, may: bool, character: str | None) -> None:
            told.append(may)

        def __enter__(self) -> "Dialog":
            return self

        def __exit__(self, *_args: Any) -> None: ...

        def ShowModal(self) -> int:
            return wx.ID_CANCEL

        def scan_command(self) -> str:
            return "construction_scan"
    monkeypatch.setattr(chores_gui, "ConstructionScanDialog", Dialog)
    f = ScanFrame(selected, read, runs)
    editing.EditingMixin.open_construction_scan(f)  # type: ignore[arg-type]
    assert told == [can_act] and f.errands == []


@pytest.mark.parametrize("after,want", [(False, "construction_scan\n"), (True, "construction_scan then=broadcast\n")])
def test_a_scan_publishes_when_it_finishes_only_when_ticked(app: Any, monkeypatch: pytest.MonkeyPatch,
                                                            after: bool, want: str) -> None:
    monkeypatch.setattr(chores_gui.constructionscan, "load", lambda: None)
    real = chores_gui.ConstructionScanDialog

    parent = wx.Frame(None)

    class Ticked(real):  # type: ignore[valid-type, misc]
        def __init__(self, _owner: Any, can_act: bool = True, character: str | None = None) -> None:
            super().__init__(parent, can_act, character)     # the stand-in frame isn't a window

        def ShowModal(self) -> int:
            self.publish_after.SetValue(after)
            self.where["announcement"].SetValue(False)
            self.where["broadcast"].SetValue(True)
            self.on_scan(wx.CommandEvent())
            return chores_gui.SCAN_CONSTRUCTIONS

        def EndModal(self, retCode: int) -> None: ...
    monkeypatch.setattr(chores_gui, "ConstructionScanDialog", Ticked)
    f = ScanFrame(1, LOGGED_IN)
    try:
        editing.EditingMixin.open_construction_scan(f)  # type: ignore[arg-type]
    finally:
        parent.Destroy()
    assert f.errands == [want]


def scanner(app: Any, monkeypatch: pytest.MonkeyPatch, said: list[str], ended: list[int]) -> tuple[Any, Any]:
    """The window on a report with a camp and a highland, its message boxes answered Yes and kept."""
    rows = [["Level 5 Supply Camp", 20.0], ["highland 80 turret", 95.0]]
    monkeypatch.setattr(chores_gui.constructionscan, "load", lambda: {"by": "Hero", "by_key": "Hero", "rows": rows})

    def box(text: str, *_args: Any) -> int:
        said.append(text)
        return wx.YES
    monkeypatch.setattr(chores_gui.wx, "MessageBox", box)
    parent = wx.Frame(None)
    d = chores_gui.ConstructionScanDialog(parent, True, "Hero")
    monkeypatch.setattr(d, "EndModal", ended.append)
    return parent, d


def test_publish_with_nothing_ticked_says_so_and_sends_nothing(app: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []
    ended: list[int] = []
    parent, d = scanner(app, monkeypatch, said, ended)
    try:
        d.where["announcement"].SetValue(False)
        d.on_publish(wx.CommandEvent())
        assert ended == [] and len(said) == 1 and "Tick at least one" in said[0]
        d.publish_after.SetValue(True)          # a scan still runs, told that it publishes nothing
        d.on_scan(wx.CommandEvent())
        assert "publishes nothing" in said[1] and d.scan_command() == "construction_scan"
        assert ended == [chores_gui.SCAN_CONSTRUCTIONS]
    finally:
        d.Destroy()
        parent.Destroy()


def test_the_confirmation_names_everything_that_will_go_out(app: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []
    ended: list[int] = []
    parent, d = scanner(app, monkeypatch, said, ended)
    try:
        for box in d.where.values():
            box.SetValue(True)
        d.per_line.SetValue(True)
        d.highlands.SetValue(True)
        d.on_highlands(wx.CommandEvent())
        assert d.text.GetValue().splitlines()[1].startswith("highland 80")
        d.publish_after.SetValue(True)
        assert d.scan_command() == "construction_scan then=announcement,broadcast,system"
        d.on_publish(wx.CommandEvent())
        assert d.kinds == "announcement,broadcast,system" and ended == [chores_gui.PUBLISH_REPORT]
        assert "as: gang announcement, broadcast, system message?" in said[0]
        assert "highland 80: turret 95.0%\nLevel 5 Supply Camp 20.0%" in said[0]      # the announcement
        assert "highland 80 turret 95.0%; Level 5 Supply Camp 20.0%" in said[0]        # the one line
        assert d.report_text().splitlines()[1] == "highland 80: turret 95.0%"          # Copy
    finally:
        d.Destroy()
        parent.Destroy()


def test_the_scanner_window_keeps_its_new_ticks(app: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chores_gui.constructionscan, "load", lambda: None)
    parent = wx.Frame(None)
    try:
        d = chores_gui.ConstructionScanDialog(parent, True)
        assert not d.taken.GetValue() and not d.publish_after.GetValue() and not d.highlands.GetValue()
        assert d.ticked() == ["announcement"]
        d.taken.SetValue(True)
        d.on_taken(wx.CommandEvent())
        d.publish_after.SetValue(True)
        d.on_publish_after(wx.CommandEvent())
        d.highlands.SetValue(True)
        d.on_highlands(wx.CommandEvent())
        d.where["system"].SetValue(True)
        d.where["announcement"].SetValue(False)
        d.on_where(wx.CommandEvent())
        d.Destroy()
        again = chores_gui.ConstructionScanDialog(parent, False)
        assert again.taken.GetValue() and again.publish_after.GetValue() and not again.publish_after.IsEnabled()
        assert again.highlands.GetValue() and again.ticked() == ["system"]
        again.Destroy()
    finally:
        parent.Destroy()


def test_the_market_window_opens_only_with_a_logged_in_character(monkeypatch: pytest.MonkeyPatch) -> None:
    errors: list[str] = []
    def error(_parent: Any, text: str) -> None:
        errors.append(text)
    monkeypatch.setattr(main, "error", error)
    opened: list[int] = []

    closed: list[str | None] = []

    class Market:
        def __init__(self, _host: Any, pid: int, _name: Any, profile: str | None = None) -> None:
            opened.append(pid)
            self.profile = profile

        def Show(self) -> None: ...
        def Raise(self) -> None: ...

        def Close(self) -> None:
            closed.append(self.profile)
    monkeypatch.setattr(main, "MarketFrame", Market)
    f: Any = ScanFrame(1, LOGIN_SCREEN)
    windows: dict[int, Any] = {}
    f.market_windows = windows
    main.MainFrame.open_market(f)
    assert opened == [] and errors == ["Log in to the character in the game first."]
    f.read = LOGGED_IN
    main.MainFrame.open_market(f)
    assert opened == [1] and windows[1].profile == HERO
    main.MainFrame.open_market(f)                      # the same character: the same window
    assert opened == [1] and closed == []


def test_the_market_window_of_another_character_is_closed_and_a_new_one_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[str | None] = []

    class Market:
        def __init__(self, _host: Any, _pid: int, _name: Any, profile: str | None = None) -> None:
            self.profile = profile

        def Show(self) -> None: ...
        def Raise(self) -> None: ...

        def Close(self) -> None:
            closed.append(self.profile)
    monkeypatch.setattr(main, "MarketFrame", Market)
    f: Any = ScanFrame(1, LOGGED_IN)
    windows: dict[int, Any] = {1: Market(None, 1, "Hero", profile=HERO)}
    f.market_windows = windows
    f.selected_profile = returning(BOBK)      # Switch account on that game
    main.MainFrame.open_market(f)
    assert closed == [HERO] and windows[1].profile == BOBK


def test_the_daily_chores_window_keeps_the_taken_highlands_tick(app: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    settings.save_profile(HERO, {"chores": {"construction": 2}})
    parent = wx.Frame(None)
    try:
        d = chores_gui.ChoresDialog(parent, HERO)
        assert d.build_highlands.GetValue() and not d.build_taken.GetValue()      # off by default
        d.build_taken.SetValue(True)
        ended: list[int] = []
        monkeypatch.setattr(d, "EndModal", ended.append)
        d.done(wx.ID_OK)
        d.Destroy()
        assert ended == [wx.ID_OK]
        saved = settings.load_profile(HERO)["chores"]
        assert saved["build_taken_highlands"] is True and saved["construction"] == 2
        again = chores_gui.ChoresDialog(parent, HERO)
        assert again.build_taken.GetValue()
        again.Destroy()
    finally:
        parent.Destroy()


def test_the_daily_chores_gang_page_has_no_repeated_alt_letter(app: Any) -> None:
    """The Gang page's fields and the bottom buttons (Check only, Start) are all in view at once."""
    parent = wx.Frame(None)
    try:
        d = chores_gui.ChoresDialog(parent, HERO)
        gang = [d.donation, d.construction, d.build_highlands, d.build_taken, d.build_cannon, d.build_supply,
                d.build_posts, d.feed, d.keep_arnebia]
        labels = [w.GetLabel() for w in gang if isinstance(w, wx.CheckBox)]
        labels += [w.GetLabel() for w in d.GetChildren() if isinstance(w, wx.Button)]
        labels += [w.GetLabel() for w in gang[0].GetParent().GetChildren() if isinstance(w, wx.StaticText)]
        letters = [label[label.index("&") + 1].lower() for label in labels if "&" in label]
        assert len(letters) == len(set(letters)), letters
        d.Destroy()
    finally:
        parent.Destroy()
