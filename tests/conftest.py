"""Shared pieces for the tests: the app on the import path, a clock the tests move by hand, and a
pretend game that casts what the bot presses the way the real one does (cooldowns, a global
cooldown, channels reported when they end, hit results with critical hits as agent v28 sends them).

Nothing here talks to a real game; the tests run anywhere with Python and numpy.
"""

from __future__ import annotations

import faulthandler
import itertools
import json
import gc
import os
import shutil
import sys

import pytest

os.environ["UNCLEFARMER_TESTING"] = "1"
faulthandler.enable()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "tests", "data")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from unclefarmer import paths, settings  # noqa: E402
from unclefarmer.clock import CLOCK  # noqa: E402
from unclefarmer.engine import combat  # noqa: E402
from unclefarmer.link import GameLink  # noqa: E402
from collections.abc import Callable, Generator, Iterable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn, ParamSpec, TypeVar, TypeVarTuple, cast

if TYPE_CHECKING:
    import simgame
    from unclefarmer.clock import Waitable
    from unclefarmer.engine.bot import Bot as RealBot
    from unclefarmer.engine.botparts.parts import Parts
    from unclefarmer.engine.elf_combos import ElfFire
    from unclefarmer.engine.hunter import Hunt
    from unclefarmer.engine.runner import Run

ME = 1001


def as_bot(stand_in: object) -> RealBot:
    """A test's stand-in bot handed to engine code that takes the Bot. A stand-in has the part of the
    Bot's surface the code under test uses (anything else fails the test loudly, as an
    AttributeError), so it can't be a Bot to the type checker: this one cast says so, for every test."""
    return cast("RealBot", stand_in)


T = TypeVar("T")


def as_kind(kind: type[T], stand_in: object) -> T:
    """as_bot for any other stand-in: a test's own object in place of one of kind (a tally, a skill
    book, a link) with the part of kind's surface the code under test uses."""
    return cast(T, stand_in)


def as_parts(stand_in: object) -> Parts:
    """as_bot for code that takes the Bot's declared surface (botparts.parts.Parts), as SkillBook does."""
    return cast("Parts", stand_in)


def elf_fire(sb: combat.SkillBook) -> ElfFire:
    """An Elf's skill book's free channel (engine/elf_combos.py)."""
    assert sb.fire is not None
    return sb.fire


def hunt_of(sb: combat.SkillBook) -> Hunt:
    """A Hunter's skill book's marks, traps and Escape (engine/hunter.py)."""
    assert sb.hunt is not None
    return sb.hunt


P = ParamSpec("P")
R = TypeVar("R")


def stand_in(real: Callable[P, R], fake: Callable[P, R]) -> Callable[P, R]:
    """A test's replacement for a function or method, shaped like the real one: the fake takes its
    parameter types from it, and the type checker says when the two no longer fit."""
    return fake


def returning(value: R) -> Callable[..., R]:
    """A stand-in that takes anything and gives back value."""
    def stand_in(*_args: object, **_kw: object) -> R:
        return value
    return stand_in


def failing(message: str) -> Callable[..., NoReturn]:
    """A stand-in that must never be called: calling it fails the test with message."""
    def stand_in(*_args: object, **_kw: object) -> NoReturn:
        pytest.fail(message)
    return stand_in


def raising_with(exc: BaseException) -> Callable[..., NoReturn]:
    """A stand-in that raises exc whatever it is called with."""
    def stand_in(*_args: object, **_kw: object) -> NoReturn:
        raise exc
    return stand_in


class JsonOnly:
    """An agent link whose JSON answers come from answer(line); every plain request says "ok"."""

    def __init__(self, answer: Callable[[str], Any]) -> None:
        self.answer = answer

    def send(self, line: str) -> str:
        return "ok"

    def json(self, line: str) -> Any:
        return self.answer(line)


Ts = TypeVarTuple("Ts")


class HostStub:
    """messages.Host with every part doing nothing: a test's host overrides the parts it uses."""

    def run_for(self, pid: int) -> Run | None:
        return None

    def call(self, fn: Callable[[*Ts], T], *args: *Ts) -> T | str | None:
        return None

    def start_bot(self, pid: int, plan: str | None) -> str | None:
        return None

    def stop_bot(self, pid: int) -> None:
        pass

    def log(self, line: str, speak: bool = False, who: str | None = None, private: bool = False) -> None:
        pass

    def character(self, pid: int) -> str | None:
        return None

    def errand_for(self, pid: int, text: str, title: str, tell: Callable[[str], None] | None = None,
                   follows: str | None = None, home: bool = False) -> str | None:
        return None

    def follow_for(self, pid: int, leader: str, tell: Callable[[str], None] | None = None) -> str | None:
        return None

    def unfollow(self, pid: int) -> str | None:
        return None


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--soak", action="store_true", default=False,
                     help="run the long soak tests (tests/test_soak.py): a pretend game for hours of game time")


def pytest_collection_finish(session: pytest.Session) -> None:
    """Every module and test of the run exists now and lives to the end: the collector is told to leave them
    alone. Each window test ends with gc.collect() (no_windows_left_open), which otherwise walked those
    half a million objects again every time: 0.1 s a test on a fast PC, several times that in CI, where the
    test job came to its 30 minute limit."""
    gc.collect()
    gc.freeze()


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Soak tests run only with --soak: minutes of real time each, too long for every commit.
    (A -m "not soak" in addopts would be replaced by check.py --quick's own -m.)"""
    if config.getoption("--soak"):
        return
    skip = pytest.mark.skip(reason="a soak test: run with --soak")
    for item in items:
        if "soak" in item.keywords:
            item.add_marker(skip)


_app_dirs = itertools.count()


@pytest.fixture(scope="session")
def _user_base(tmp_path_factory: pytest.TempPathFactory) -> Generator[str, None, None]:
    """One folder for the session's per-test app folders; it all goes at the end."""
    base = tmp_path_factory.mktemp("app")
    yield str(base)
    shutil.rmtree(base, ignore_errors=True)


@pytest.fixture
def allow_ignored_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test that deliberately exercises a best-effort fallback rather than hiding a bug."""
    monkeypatch.delenv("UNCLEFARMER_TESTING", raising=False)


@pytest.fixture(autouse=True)
def silent(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test speaks through the screen reader: a real window's line (test_shortcuts_real_window's bad
    shortcut) was read aloud by NVDA during the suite. The speech module finds no NVDA DLL; a test of
    speech itself puts its own fake one in place (its monkeypatch runs after this one)."""
    from unclefarmer import speech
    monkeypatch.setattr(speech, "_tried", True)
    monkeypatch.setattr(speech, "_dll", None)


@pytest.fixture(autouse=True)
def no_connectivity_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test's words depend on whether this computer has internet: Windows is not asked (netstate.down
    says it can't tell). A test of that puts its own answer in place."""
    from unclefarmer import netstate
    monkeypatch.setattr(netstate, "_level", lambda: None)


@pytest.fixture(autouse=True)
def no_games_of_this_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test's words depend on a Mist World running on this computer without the agent
    (gameinstall.unlinked_games, said at a start with no game). A test of that puts its own in place."""
    from unclefarmer import gameinstall

    def none() -> list[tuple[int, str]]:
        return []
    monkeypatch.setattr(gameinstall, "unlinked_games", none)


@pytest.fixture(autouse=True)
def no_message_boxes(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test opens a Windows message box: the update code shows one where nothing else can speak
    (a copier whose rollback failed, the app that finds an update it cannot recover). A test of those
    puts its own stand-in in place (its monkeypatch runs after this one)."""
    if os.name == "nt":
        import ctypes
        def no_box(*args: object) -> int:
            return 0
        monkeypatch.setattr(ctypes.windll.user32, "MessageBoxW", no_box)


@pytest.fixture(autouse=True)
def no_signing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Many tests offer a made-up release without a signature, which the app refuses once it lists a
    key for that channel. They never see those keys, whatever the app ships; the tests of the signing
    itself (test_update_mandatory and others) list test keys of their own."""
    from unclefarmer import update_keys, update_trust
    keys = [k for k in update_keys.KEYS if k["role"] != "primary"]
    monkeypatch.setattr(update_keys, "KEYS", keys)
    monkeypatch.setattr(update_trust, "KEYS", keys)


@pytest.fixture(autouse=True)
def silencer_memory_clean(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Sound Silencer remembers, in memory, which games a script holds the mute list of (HELD) and which
    still wait for the saved list (STALE), by process number: a test never sees what another left there."""
    from unclefarmer import silencer
    monkeypatch.setattr(silencer, "_state", {})
    monkeypatch.setattr(silencer, "_turns", {})


def _wx_app() -> Any | None:
    """The real wx module and its app, when a test has made them: wx is never imported just for this, and a
    test that puts a stand-in module of its own in sys.modules (no GetApp) has no window to look after."""
    wx = sys.modules.get("wx")
    get_app = getattr(wx, "GetApp", None)
    app = get_app() if callable(get_app) else None
    return wx if app is not None else None


_wx_session_app: Any = None


def _keep_wx_app() -> bool:
    """Make the wx app before a test that may use it, so that the test's own `wx.GetApp() or wx.App(False)`
    takes this one and the app outlives the test body. A test's own app is lost when the test returns, and
    with it the cleanup below: dialogs destroyed but not yet deleted stayed open until the process ended
    ("UnregisterClass failed ... windows still open in this class"). Only where a test file has already
    imported the real wx. True when the app was made here."""
    global _wx_session_app
    wx = sys.modules.get("wx")
    if _wx_session_app is not None or wx is None or not hasattr(wx, "App") or not hasattr(wx, "GetApp"):
        return False
    if wx.GetApp() is not None:
        return False
    try:
        _wx_session_app = wx.App(False)
    except Exception:                               # no desktop to make an app on: the tests skip themselves
        _wx_session_app = None
    return _wx_session_app is not None


@pytest.fixture(autouse=True, scope="session")
def let_go_of_the_wx_app() -> Generator[None, None, None]:
    """The kept wx app is let go of before the process ends, as every test's own copy used to be: a program
    that ends with it still alive sometimes failed in a COM call of the input method (0x80010108)."""
    global _wx_session_app
    yield
    wx = sys.modules.get("wx")
    if _wx_session_app is not None and wx is not None:
        for window in list(wx.GetTopLevelWindows()):
            try:
                window.Destroy()
            except RuntimeError:
                pass
        _wx_session_app.ProcessPendingEvents()
        _wx_session_app.Yield(True)
    _wx_session_app = None
    gc.collect()


@pytest.fixture(autouse=True)
def no_windows_left_open() -> Generator[None, None, None]:
    """Windows gives one process about 10,000 window objects, and a test that opens a window and does not
    destroy it keeps its share until the process ends: a full run on Windows then ended in "error 1158"
    and access violations in whatever window test came last. A top-level window that a test left open is
    destroyed when it ends. Windows that were already open when the test began (a module's own frame
    fixture, made before this one) are left alone."""
    made_here = _keep_wx_app()
    real = _wx_app()
    before: set[int] = {w.GetHandle() for w in real.GetTopLevelWindows()} if real is not None else set()
    yield
    # A test's stand-in wx can still be in sys.modules here (its monkeypatch is undone later): taken for "no
    # app", it left the app made above alive, and nothing was cleaned up after any later test of the process
    wx = real if real is not None else _wx_app()
    if wx is None or wx.GetApp() is None:
        return
    for window in list(wx.GetTopLevelWindows()):
        try:
            if window.GetHandle() not in before:
                window.Destroy()
        except RuntimeError:
            pass                                    # already gone: nothing to destroy
    # Destroy() only queues a window for deletion, which the idle step of an event loop carries out: a test
    # has no loop, so the step is made here (without it the windows, destroyed or not, stay allocated)
    app = wx.GetApp()
    app.ProcessPendingEvents()
    app.Yield(True)
    global _wx_session_app
    if made_here and not wx.GetTopLevelWindows():
        del app                                     # let the app go as it did when each test made its own
        _wx_session_app = None
        gc.collect()


@pytest.fixture(autouse=True)
def user_dirs(_user_base: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every folder the app writes to, inside this test's own temp folder.

    The app is portable and writes next to itself (plans, profiles, logs, settings, message
    files, results). A test that forgets to point one of those at a temp folder used to write into the
    checkout: harmless for git (they are ignored) but it pollutes the developer's own data.
    Individual test files can still redirect a folder further (a test's monkeypatch runs after
    this one)."""
    app = os.path.join(_user_base, str(next(_app_dirs)))
    for name, sub in (("LOGS", "logs"), ("PLANS", "plans"), ("SCRIPTS", "scripts"), ("PROFILES", "profiles"),
                      ("MARKET", "market")):
        monkeypatch.setattr(paths, name, os.path.join(app, sub))
        os.makedirs(os.path.join(app, sub))
    monkeypatch.setattr(paths, "SETTINGS", os.path.join(app, "settings.json"))
    from unclefarmer import messages          # imported here: conftest must stay cheap to import
    monkeypatch.setattr(messages, "MESSAGES_DIR", os.path.join(app, "messages"))
    monkeypatch.setattr(messages, "REPLIES_FILE", os.path.join(app, "messages", "replies.txt"))
    monkeypatch.setattr(messages, "GOODBYES_FILE", os.path.join(app, "messages", "goodbyes.txt"))
    from unclefarmer import stats
    monkeypatch.setattr(stats, "RESULTS", os.path.join(app, "results"))     # (made when a result is written, as in the app)
    from unclefarmer import errors
    monkeypatch.setattr(errors, "_noted", set[tuple[str, str]]())     # carried-on failures are noted per test
    from unclefarmer import gameids, learnids
    gameids.forget()            # no table read for another test's folders
    # each test notes the game's numbers apart: nothing a test noted is saved when Python exits
    monkeypatch.setattr(learnids, "_notes", learnids.Notes())
    from unclefarmer import playernames
    monkeypatch.setattr(playernames, "store", playernames.Store())       # and the players' names
    from unclefarmer.engine import npccheck
    monkeypatch.setattr(npccheck, "store", npccheck.Store())             # and the NPCs talked to


@pytest.fixture
def update_inline(monkeypatch: pytest.MonkeyPatch) -> None:
    """The update window's worker thread run on the spot, and its hand-back to the window's thread
    (wx.CallAfter) called at once: what install_update does is seen when it returns."""
    pytest.importorskip("wx")
    from unclefarmer.gui.mainparts import updates

    class Inline:
        def __init__(self, target: Callable[..., object], daemon: bool = False,
                     kwargs: dict[str, Any] | None = None) -> None:
            self.target, self.kwargs = target, kwargs or {}

        def start(self) -> None:
            self.target(**self.kwargs)

    def now(callback: Callable[..., object], *args: object) -> None:
        callback(*args)
    monkeypatch.setattr(updates.threading, "Thread", Inline)
    monkeypatch.setattr(updates.wx, "CallAfter", now)


@pytest.fixture
def sim_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Callable[..., simgame.SimGame], None, None]:
    """A pretend game (tests/simgame.py) maker, and the app as the player runs it: best-effort
    failures carried on from (not raised), its agent folder and results inside the test's own
    folder, the farming day's stop off (a game night here crosses it in seconds)."""
    import simgame                   # imported here: conftest must stay cheap to import
    from unclefarmer import jsonio, stats
    monkeypatch.delenv("UNCLEFARMER_TESTING", raising=False)
    monkeypatch.setattr(paths, "AGENT_RUN", str(tmp_path / "run"))
    monkeypatch.setattr(stats, "RESULTS", str(tmp_path / "results"))
    jsonio.save(paths.SETTINGS, {"daily_stop": False})
    games: list[simgame.SimGame] = []
    # The pretend game's map is a walled cave from the game's data (Spider cave, 1503 by default) that
    # stands in for a farming map: it isn't a dungeon the bot must wait in (engine/dungeonhold.py).
    from unclefarmer.engine import dungeonhold
    real_kept = dungeonhold.kept
    sim_maps: set[int] = set()

    def kept(mid: int) -> str | None:
        return None if int(mid) in sim_maps else real_kept(mid)
    monkeypatch.setattr(dungeonhold, "kept", kept)

    def new_game(seed: int = 7, map_id: int = 1503, monsters: int = 12, start: float | None = None,
                 *, level: int = 60) -> simgame.SimGame:
        """start: the game clock's start (epoch seconds); none given, now. A test whose numbers must
        come out the same every time gives one (with random.seed: the bot's own random patrol)."""
        clock = simgame.SimClock(start) if start is not None else None
        g = simgame.SimGame(paths.AGENT_RUN, map_id=map_id, clock=clock, seed=seed, monsters=monsters, level=level)
        sim_maps.add(int(map_id))
        games.append(g)
        return g
    yield new_game
    for g in games:
        g.close()


def data(name: str) -> Any:
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def skill_info() -> dict[str, dict[str, Any]]:
    """Every class skill from the game's own texts (data/skills.json), by name."""
    return {s["name"]: s for rows in combat.knowledge().values() for s in rows}


class Clock:
    """The bot's clock for code under test: moves only when a test moves it."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def time(self) -> float:
        return self.now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def wait(self, event: Waitable, timeout: float | None = None) -> bool:
        if event.is_set():
            return True
        if hasattr(event, "clock"):
            return event.wait(timeout)
        if timeout:
            self.now += timeout
        return False


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c.time)
    monkeypatch.setattr(CLOCK, "sleep", c.sleep)
    monkeypatch.setattr(CLOCK, "wait", c.wait)
    return c


class Game:
    """The game's side of a fight: the agent link the SkillBook talks to.

    skills  the skill names on the attack keys, in key order
    talents activated talent names (one more, on the other path, is listed but not activated)
    crit    crit(name, n) -> True when the n-th cast (of any skill) is a critical hit
    resets  {trigger skill or "*": (talent, skill)}: a crit of trigger ends that skill's cooldown,
            as the talent's text says the game does
    """

    def __init__(self, clock: Clock, skills: Sequence[str], talents: Sequence[str] = (), version: int = 28, gcd: float = 1.2,
                 crit: Callable[[str, int], bool] | None = None, resets: dict[str, tuple[str, str]] | None = None,
                 cd_less: dict[str, float] | None = None) -> None:
        self.clock, self.skills, self.talents, self.version, self.gcd = clock, list(skills), list(talents), version, gcd
        self.crit: Callable[[str, int], bool] = crit or (lambda name, n: False)
        self.resets = resets or {}
        self.cd_less = cd_less or {}
        self.info = skill_info()
        self.last: dict[str, float] = {}
        self.gcd_end = 0.0
        self.casts: list[dict[str, Any]] = []
        self.log: list[str] = []          # names cast, "*" marks a critical hit
        self.n = 0

    # the agent link
    def send(self, line: str) -> str:
        return "mwagent %d" % self.version if line == "version" else "tapped"

    def json(self, line: str) -> Any:
        if line == "mem skills":
            return {"combat": [{"id": i + 1, "name": n} for i, n in enumerate(self.skills)],
                    "attack_keys": {str(i + 1): i + 1 for i in range(len(self.skills))},
                    "talents": [{"id": 900 + i, "b": 1, "name": t} for i, t in enumerate(self.talents)]
                    + [{"id": 999, "b": 0, "name": "Aspect of the Monkey"}]}
        if line == "mem modes":
            return {"swap_attack": True}
        if line.startswith("casts"):
            since = int(line.split()[1])
            return {"casts": [c for c in self.casts if since < c["t"] <= self.clock.now * 1000]}
        return {}

    # what a key press does in the game
    def press(self, name: str) -> bool:
        now = self.clock.now
        s = self.info[name]
        cd = max(0.0, (s.get("cd") or 0) - self.cd_less.get(name, 0))
        if (now < self.gcd_end and not s.get("no_gcd")) or now - self.last.get(name, -1e9) < cd:
            return False
        self.n += 1
        t = now + (s.get("cast") or 0) + 0.2        # reported a round trip later, after any channel
        self.last[name] = t
        if not s.get("no_gcd"):
            half = name == "Leap Slash" and "Powerful Leap Attack" in self.talents
            self.gcd_end = t + self.gcd * (0.5 if half else 1.0)
        crit = self.crit(name, self.n)
        row: dict[str, Any] = {"t": int(t * 1000), "caster": ME, "seq": self.n, "skill": "Level 5 " + name}
        if self.version >= 28:
            row["hits"] = [[-5, 5 if crit else 3, 20000]]
        self.casts.append(row)
        self.log.append(name + ("*" if crit else ""))
        for trigger, (talent, skill) in self.resets.items():
            if crit and trigger in (name, "*") and talent in self.talents:
                self.last.pop(skill, None)
        return True


class Bot:
    """The few Bot methods the SkillBook uses."""

    def __init__(self, game: GameLink, profile: dict[str, Any] | None = None) -> None:
        self.follow_buffs = False
        self.following: str | None = None        # the follow run's player (combat holds buffs for it)
        self.a = game
        self.p = dict(settings.PROFILE_DEFAULTS, points_key="")
        self.p.update(profile or {})
        self.retreating = self.resting = False
        self.clock: Clock | None = getattr(game, "clock", None)
        self.lines: list[str] = []

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)

    def attackers(self) -> set[int]:
        return set()

    def ui(self) -> dict[str, Any]:
        return {"attack_page": 0}

    def wait_keys_free(self) -> None:
        pass

    def sleep(self, seconds: float) -> None:
        pass


def fight(clock: Clock, skills: Sequence[str], talents: Sequence[str] = (), seconds: float = 30, pack: int = 1,
          dist: float = 4.0, mob_hp: int = 50000, profile: dict[str, Any] | None = None,
          crit: Callable[[str, int], bool] | None = None, version: int = 28, gcd: float = 1.2,
          resets: dict[str, tuple[str, str]] | None = None,
          cd_less: dict[str, float] | None = None) -> tuple[Game, Bot, combat.SkillBook]:
    """Run a fight against the pretend game; returns (game, bot, skillbook)."""
    g = Game(clock, skills, talents, version=version, gcd=gcd, crit=crit, resets=resets, cd_less=cd_less)
    b = Bot(g, profile)
    sb = combat.SkillBook(as_parts(b))
    me = {"id": ME, "x": 50, "y": 50, "hp": 100000, "maxhp": 100000}
    mobs = [{"id": -5 - i, "x": 50 + dist, "y": 50 + i * 0.5, "hp": mob_hp, "maxhp": mob_hp, "name": "Wolf",
             "kind": "monster", "side": 1} for i in range(pack)]
    snap: dict[str, Any] = {"self": me, "entities": [me] + mobs}
    end = clock.now + seconds
    while clock.now < end:
        r = sb.pick(snap, mobs[0], burst=True)
        if isinstance(r, tuple):
            # the bot's press burst: press until the game casts it, for at most burst_time
            began = clock.now
            while clock.now - began < sb.burst_time(r[1]):
                if g.press(r[1]):
                    break
                clock.advance(0.05)
            else:
                sb.refuse(r[1], clock.now)
            while g.casts and clock.now * 1000 < g.casts[-1]["t"]:
                clock.advance(0.05)
            sb.read_casts(ME)
        clock.advance(0.05)
    return g, b, sb


def followed_by(log: Iterable[str], a: str, b: str) -> tuple[int, int]:
    """(how often a was cast and b straight after, how often a was cast with something after)."""
    names = [x.rstrip("*") for x in log]
    total = sum(1 for i in range(len(names) - 1) if names[i] == a)
    hits = sum(1 for i in range(len(names) - 1) if names[i] == a and names[i + 1] == b)
    return hits, total
