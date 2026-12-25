# pyright: reportPrivateUsage=false
# White-box: the sound tests make the real script runner's own steps stand in for its lines.
"""Every way a run can end must leave the game safe, whatever the reason.

test_runner.py checks the individual endings. This file checks what they have in common, as
invariants that must hold on EVERY exit path, so a new `except` branch or a refactor of Run.run()
can't quietly skip a cleanup step:

  * the connection to the game is closed;
  * the keys this run held are let go (its own, never another controller's);
  * speech the bot muted is switched back on, unless the player chose otherwise;
  * the sounds a script muted (sound_mute) are back to the Sound Silencer's saved list - given back by the
    script that muted, as it ends (a Before or After farming step is one, so it does it at its own end), and
    never by the run;
  * the after-stop action (close the game) happens only when a farming run ended by itself;
  * the player who asked for the run is told why it stopped (unless they pressed Stop);
  * a failing cleanup step is logged and never takes the run thread down.
"""

from __future__ import annotations

from typing import Any, NoReturn, cast

import pytest
from test_runner import FakeBot, FakeLink, FakeRunner, FakeTally, FarmingRunner, bot_of, make
from conftest import as_bot, as_kind, stand_in

from unclefarmer import paths, settings, silencer
from unclefarmer.engine import script as script_mod, triggers
from unclefarmer.engine.bot import Stopped
from unclefarmer.link import AgentError
from pathlib import Path
from unclefarmer.engine.botparts.parts import Parts


class Raises(FakeRunner):
    """A script runner that ends the run by raising `exc`."""

    exc: BaseException = RuntimeError("never raised")

    def run(self) -> None:
        super().run()
        raise self.exc


def raising(exc: BaseException) -> type[Raises]:
    class Raising(Raises):
        pass
    Raising.exc = exc
    return Raising


class LetGoBot(FakeBot):
    """A bot that has let_go(): the run must prefer it to the blunt `keysup`."""

    def __init__(self, *a: Any, **k: Any) -> None:
        super().__init__(*a, **k)
        self.let_go_calls = 0

    def let_go(self) -> None:
        self.let_go_calls += 1


STAY = Stopped("called away")
STAY.stay = True
ENDINGS: dict[str, type[FakeRunner]] = {
    "finished": FarmingRunner,
    "stopped": raising(Stopped("a stop rule")),
    "stopped-and-stay": raising(STAY),
    "script-error": raising(script_mod.ScriptError(2, "bad")),
    "agent-lost": raising(AgentError("closed")),
    "agent-missing": raising(AgentError("no_game")),
    "os-error": raising(OSError("pipe broke")),
    "bug": raising(ValueError("a bug in the bot")),
}


@pytest.mark.parametrize("ending", ENDINGS)
def test_every_ending_closes_the_link_and_lets_go_of_the_keys(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ending: str, allow_ignored_failures: None):
    run, links, _, _done = make(monkeypatch, tmp_path, runner=ENDINGS[ending])
    run.run()
    assert links[0].closed is True
    assert "keysup" in links[0].sent       # FakeBot has no let_go: the blunt release is the fallback


@pytest.mark.parametrize("ending", ENDINGS)
def test_every_ending_prefers_letting_go_of_only_its_own_keys(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ending: str,
                                                              allow_ignored_failures: None):
    from unclefarmer.engine import runner as R
    run, links, _, _ = make(monkeypatch, tmp_path, runner=ENDINGS[ending])
    monkeypatch.setattr(R, "Bot", LetGoBot)
    run.run()
    assert as_kind(LetGoBot, run.bot).let_go_calls == 1
    assert "keysup" not in links[0].sent   # a `keysup` could drop another controller's keys


@pytest.mark.parametrize("ending", ENDINGS)
def test_every_ending_turns_the_game_speech_back_on(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ending: str, allow_ignored_failures: None):
    run, links, _, _ = make(monkeypatch, tmp_path, runner=ENDINGS[ending], app={"game_speech": "running"})
    run.run()
    sent = links[0].sent
    assert "speech off" in sent
    assert sent.index("speech on") > sent.index("speech off")


def test_speech_the_player_switched_off_by_hand_stays_off(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    run, links, _, _ = make(monkeypatch, tmp_path, app={"game_speech": "running"})
    run.speech_choice = "off"
    run.run()
    assert "speech on" not in links[0].sent


# ---------------------------------------------------------------- the after-stop action
@pytest.mark.parametrize("ending,closes", [
    ("finished", True),             # farming ran out its plan: close
    ("stopped", True),              # a stop rule fired by itself: still the end of farming
    ("stopped-and-stay", False),    # called away by a player: not the end of farming
    ("agent-lost", False),          # the game is gone or broken: nothing to close
    ("os-error", False),
])
def test_after_stop_only_closes_the_game_when_farming_ended_by_itself(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ending: str, closes: bool):
    class Farm(ENDINGS[ending]):
        def run(self) -> None:
            self.bot.farmed = True
            super().run()

    run, links, _, _ = make(monkeypatch, tmp_path, runner=Farm, app={"after_stop": "close_game"})
    run.run()
    assert ("closegame" in links[0].sent) is closes


def test_pressing_stop_never_closes_the_game(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    class StopPressed(FarmingRunner):
        def run(self) -> None:
            super().run()
            self.bot.stop_event.set()
            raise Stopped("stopped by the player")

    run, links, _, _ = make(monkeypatch, tmp_path, runner=StopPressed, app={"after_stop": "close_game"})
    run.run()
    assert run.ended_by_itself is False
    assert "closegame" not in links[0].sent


@pytest.mark.parametrize("setting", ["nothing", "", "garbage"])
def test_after_stop_nothing_means_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, setting: str):
    run, links, _, _ = make(monkeypatch, tmp_path, runner=FarmingRunner, app={"after_stop": setting})
    run.run()
    assert "closegame" not in links[0].sent


def test_a_shutdown_closes_the_game_too_and_arms_the_agent_first(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    run, links, _, _ = make(monkeypatch, tmp_path, runner=FarmingRunner, app={"after_stop": "shutdown"})
    run.run()
    sent = links[0].sent
    assert sent[-2:] == ["arm", "closegame"]       # the agent is armed right before the game is closed


# ---------------------------------------------------------------- guarding after an early stop
def test_an_early_stop_leaves_the_character_somewhere_safe(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    run, _, _, _ = make(monkeypatch, tmp_path, runner=raising(Stopped("stuck")))
    run.run()
    assert run.bot is not None
    assert bot_of(run).defend_calls == 1 and bot_of(run).finish_calls == 1


def test_being_called_away_guards_but_stays_where_it_is(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    run, _, _, _ = make(monkeypatch, tmp_path, runner=raising(STAY))
    run.run()
    assert run.bot is not None
    assert bot_of(run).defend_calls == 1 and bot_of(run).finish_calls == 0


def test_a_bug_still_guards_the_character(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, allow_ignored_failures: None):
    # "a bug is no reason to stand still while monsters hit us"
    run, _, logs, _done = make(monkeypatch, tmp_path, runner=raising(ValueError("boom")))
    run.run()
    assert run.bot is not None
    assert bot_of(run).defend_calls == 1
    assert any("unexpected error" in line for line, _ in logs)


def test_the_walking_assistant_is_never_guarded(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    run, _, _, _ = make(monkeypatch, tmp_path, walk=True, runner=raising(Stopped("stuck")))
    run.run()
    assert run.bot is not None
    assert bot_of(run).defend_calls == 0 and bot_of(run).finish_calls == 0


# ---------------------------------------------------------------- telling the player
def test_the_player_who_asked_is_told_why_the_run_stopped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    run, _, _, _ = make(monkeypatch, tmp_path, runner=raising(Stopped("lost sight of them")))
    told: list[str] = []
    run.tell = told.append
    run.run()
    assert told == ["Stopped: lost sight of them"]


def test_nobody_is_told_after_pressing_stop(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    class StopPressed(FakeRunner):
        def run(self) -> None:
            self.bot.stop_event.set()
            raise Stopped("stopped by the player")

    run, _, _, _ = make(monkeypatch, tmp_path, runner=StopPressed)
    told: list[str] = []
    run.tell = told.append
    run.run()
    assert told == []


def test_nobody_is_told_about_a_normal_arrival(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    run, _, _, _ = make(monkeypatch, tmp_path, walk=True)
    told: list[str] = []
    run.tell = told.append
    run.run()
    assert told == []


def test_a_failing_tell_does_not_kill_the_run_thread(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, allow_ignored_failures: None):
    run, links, _, _ = make(monkeypatch, tmp_path, runner=raising(Stopped("x")))

    def broken(_line: str) -> NoReturn:
        raise RuntimeError("the private message failed")

    run.tell = broken
    run.run()                                      # must not raise
    assert links[0].closed is True


# ---------------------------------------------------------------- cleanup that itself fails
def test_a_dead_link_during_cleanup_is_logged_and_the_link_still_closed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    from unclefarmer.engine import runner as R
    run, links, logs, _ = make(monkeypatch, tmp_path, runner=FarmingRunner, app={"after_stop": "close_game"})
    make_link = R.AgentLink

    def dying_link(pid: int | None = None, **kw: object) -> FakeLink:
        link = as_kind(FakeLink, make_link(pid))
        real_send = link.send

        def send(line: str) -> str:
            if line == "keysup":
                link.sent.append(line)
                raise OSError("the game exited")
            return real_send(line)

        link.send = send
        return link

    monkeypatch.setattr(R, "AgentLink", dying_link)
    run.run()                                      # must not raise
    assert any("couldn't finish at the game's end" in line for line, _ in logs)
    assert links[0].closed is True


def test_results_are_saved_even_when_finishing_them_fails_twice(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, allow_ignored_failures: None):
    from unclefarmer import stats
    run, _, logs, _ = make(monkeypatch, tmp_path, runner=FarmingRunner)

    class BrokenTally(FakeTally):
        saved = False

        def finish(self, bot: Parts | None=None) -> None:
            raise RuntimeError("bad sheet")

        def save(self) -> None:
            type(self).saved = True

    monkeypatch.setattr(stats, "Tally", BrokenTally)
    run.run()
    assert any("couldn't finish the results" in line for line, _ in logs)
    assert BrokenTally.saved is True               # the player still gets what the run earned


# ---------------------------------------------------------------- the sounds a script muted
def sound_status(line: str) -> dict[str, Any]:
    return dict(hooked=True, reason="", watch="off", mute=line.split(" ", 1)[1], observed=0, dropped=0,
                live_muted=0, unsupported=0)


def talking_links(monkeypatch: pytest.MonkeyPatch, order: list[str], refuse: str = "") -> None:
    """The run's links also answer the sound commands, and everything sent to them is kept in `order`.
    A request that starts with `refuse` fails, as an agent that can't do it would."""
    from unclefarmer.engine import runner as R
    make_link = R.AgentLink

    def link_for(pid: int | None = None, **kw: object) -> FakeLink:
        link = as_kind(FakeLink, make_link(pid))
        send, ask = link.send, link.json

        def sends(line: str) -> str:
            order.append(line)
            return send(line)

        def asks(line: str) -> Any:
            order.append(line)
            if refuse and line.startswith(refuse):
                raise AgentError("no sound control")
            return sound_status(line) if line.startswith("soundmute") else ask(line)
        link.send, link.json = sends, asks
        return link
    monkeypatch.setattr(R, "AgentLink", link_for)


class ScriptableBot(FakeBot):
    """A bot with what the real script runner asks of it between two lines (and what a step of a list asks:
    the watches its own stop rules would add)."""

    def __init__(self, *a: Any, **k: Any) -> None:
        super().__init__(*a, **k)
        self.watches: list[Any] = []

    def check(self) -> None:
        pass


REAL_SCRIPT = cast("type[FakeRunner]", script_mod.Runner)      # (make() takes a stand-in; here the real one)


def scriptable(monkeypatch: pytest.MonkeyPatch) -> None:
    """The run's bot is one the real script runner can run lines on."""
    from unclefarmer.engine import runner as R
    monkeypatch.setattr(R, "Bot", ScriptableBot)


def muting(runner: type[FakeRunner]) -> type[FakeRunner]:
    """The same ending, as the end of a REAL script that took the game's mute list: its own `sound_mute 7` line
    runs, then the stand-in's ending (it farms, stops, raises...), all inside the real Runner.run(), whose own
    `finally` is what gives the saved list back. The stand-in stays the run's script (its class attributes, its
    farm line), so the run goes through what it does today; only the real script is run inside it."""
    class Muting(runner):
        def run(self) -> None:
            real = script_mod.Runner(as_bot(self.bot), "sound_mute 7")

            def lines() -> None:
                real.block(real.main)           # `sound_mute 7`, a real line
                runner.run(self)                # the ending the stand-in gives it

            real._run_lines = lines
            real.run()
    return Muting


@pytest.mark.parametrize("ending", ENDINGS)
def test_every_ending_puts_the_sound_silencers_list_back_at_the_scripts_end(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ending: str, allow_ignored_failures: None):
    order: list[str] = []
    run, links, _, _ = make(monkeypatch, tmp_path, runner=muting(ENDINGS[ending]))
    scriptable(monkeypatch)
    talking_links(monkeypatch, order)
    run.run()
    assert order.count("soundmute 7") == 1 and order.count("soundmute off") == 1    # (no list saved: it plays again)
    assert order.index("soundmute 7") < order.index("soundmute off") < order.index("keysup")    # at its end, not the run's
    assert links[0].closed is True
    assert not silencer.script_holds(999) and not silencer.needs_putting_back(999)


@pytest.mark.parametrize("ending", ENDINGS)
def test_a_run_that_never_muted_says_nothing_about_sounds(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ending: str,
                                                          allow_ignored_failures: None):
    settings.update_app({"sound_silencer": [dict(id=101, name="", muted=True)]})
    order: list[str] = []
    run, _, _, _ = make(monkeypatch, tmp_path, runner=ENDINGS[ending])
    talking_links(monkeypatch, order)
    run.run()
    assert not [line for line in order if line.startswith("sound")]


def test_the_saved_list_is_back_before_the_game_is_closed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """The list goes back as the script ends, so before the run's own end: its speech, then the game closed."""
    settings.update_app({"sound_silencer": [dict(id=101, name="", muted=True)]})
    order: list[str] = []
    run, _, _, _ = make(monkeypatch, tmp_path, runner=muting(FarmingRunner), app={"after_stop": "close_game",
                                                                                  "game_speech": "running"})
    scriptable(monkeypatch)
    talking_links(monkeypatch, order)
    run.run()
    assert order.index("soundmute 101") < order.index("speech on") < order.index("closegame")


def test_pressing_stop_puts_the_list_back_over_a_new_connection_first(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """The app waits a few seconds for a stopped run: its own link may be the one that hangs."""
    class StopPressed(FarmingRunner):
        def run(self) -> None:
            super().run()
            self.bot.stop_event.set()
            raise Stopped("stopped by the player")      # (raised inside the real script that muted)

    order: list[str] = []
    asked: list[str] = []

    class Fresh:
        def __init__(self, pid: int | None = None, **kw: object) -> None:
            pass

        def __enter__(self) -> "Fresh":
            return self

        def __exit__(self, *exc: object) -> None:
            pass

        def json(self, line: str) -> Any:
            asked.append(line)
            return sound_status(line)
    run, _, _, _ = make(monkeypatch, tmp_path, runner=muting(StopPressed))
    scriptable(monkeypatch)
    talking_links(monkeypatch, order)
    monkeypatch.setattr(silencer, "AgentLink", Fresh)
    run.run()
    assert asked == ["soundmute off"] and "soundmute off" not in order


def test_a_put_back_that_fails_is_logged_and_the_run_still_ends(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    from unclefarmer.engine import runner as R
    run, links, logs, done = make(monkeypatch, tmp_path, runner=muting(FarmingRunner))
    scriptable(monkeypatch)
    make_link = R.AgentLink

    def link_for(pid: int | None = None, **kw: object) -> FakeLink:
        link = as_kind(FakeLink, make_link(pid))
        plain = link.json

        def asks(line: str) -> Any:
            if line.startswith("soundmute"):
                if line == "soundmute 7":
                    return sound_status(line)           # the script's own mute went in; only the put back fails
                raise AgentError("no sound")
            return plain(line)
        link.json = asks
        return link
    monkeypatch.setattr(R, "AgentLink", link_for)
    run.run()                                              # must not raise
    assert any("the Sound Silencer's list wasn't put back: no sound" in line for line, _ in logs)
    assert links[0].closed is True and done and silencer.needs_putting_back(999)


def test_the_list_is_back_before_the_keys_are_let_go_so_a_failing_let_go_cannot_keep_it(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    from unclefarmer.engine import runner as R
    order: list[str] = []
    run, _links, logs, _ = make(monkeypatch, tmp_path, runner=muting(FarmingRunner))
    scriptable(monkeypatch)
    talking_links(monkeypatch, order)
    make_link = R.AgentLink
    back_when_it_failed: list[bool] = []

    def dying_link(pid: int | None = None, **kw: object) -> FakeLink:
        link = as_kind(FakeLink, make_link(pid))
        send = link.send

        def sends(line: str) -> str:
            if line == "keysup":
                back_when_it_failed.append("soundmute off" in order)
                raise OSError("the game exited")
            return send(line)
        link.send = sends
        return link
    monkeypatch.setattr(R, "AgentLink", dying_link)
    run.run()
    assert back_when_it_failed == [True] and order.count("soundmute off") == 1
    assert any("couldn't finish at the game's end" in line for line, _ in logs)


def test_a_run_never_gives_the_list_back_itself(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """The put back is the script's: a run whose scripts never muted says nothing about sounds, even in a game
    that something else holds (the run is not the one to let it go)."""
    settings.update_app({"sound_silencer": [dict(id=101, name="", muted=True)]})
    silencer.script_takes(999)
    order: list[str] = []
    run, _, _, _ = make(monkeypatch, tmp_path, runner=FarmingRunner)
    talking_links(monkeypatch, order)
    run.run()
    assert not [line for line in order if line.startswith("soundmute")]
    assert silencer.script_holds(999)


def test_each_script_of_a_run_gives_the_list_back_at_its_own_end(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """The real order of a run: a Before step that mutes, the farm, an After step that mutes. Each one is a script,
    and each gives the saved list back when it ends: the farm begins with the list saved, the step's mute gone."""
    from unclefarmer import scan as scan_mod
    settings.update_app({"sound_silencer": [dict(id=101, name="", muted=True)]})
    Path(paths.SCRIPTS, "before.mwf").write_text("sound_mute 7\nsay before\n", encoding="utf-8")
    Path(paths.SCRIPTS, "after.mwf").write_text("sound_mute 9\nsay after\n", encoding="utf-8")
    profile = {"trigger_sequences": {"before": {"steps": [triggers.step("script:before")]},
                                     "after": {"steps": [triggers.step("script:after")]}},
               "skip_before_on_farm": False}
    order: list[str] = []
    held_at_the_farm: list[bool] = []

    class Farm(FarmingRunner):
        def run(self) -> None:
            order.append("farm")
            held_at_the_farm.append(silencer.script_holds(999))
            super().run()
    run, links, _, _ = make(monkeypatch, tmp_path, runner=Farm)
    scriptable(monkeypatch)
    monkeypatch.setattr(scan_mod, "scan_and_save", stand_in(scan_mod.scan_and_save,
                                                            lambda link, character, game_folder="": (dict(profile), {})))
    talking_links(monkeypatch, order)
    run.run()
    told = [line for line in order if line.startswith("soundmute") or line in ("farm", "keysup")]
    assert told == ["soundmute 7", "soundmute 101", "farm", "soundmute 9", "soundmute 101", "keysup"]
    assert held_at_the_farm == [False]                      # no script holds the game as the farm begins
    assert links[0].closed is True and not silencer.script_holds(999) and not silencer.needs_putting_back(999)


def test_a_step_that_mutes_and_a_main_script_that_mutes_each_give_the_list_back(monkeypatch: pytest.MonkeyPatch,
                                                                              tmp_path: Path):
    from unclefarmer import scan as scan_mod
    settings.update_app({"sound_silencer": [dict(id=101, name="", muted=True)]})
    Path(paths.SCRIPTS, "before.mwf").write_text("sound_mute 6\n", encoding="utf-8")
    profile = {"trigger_sequences": {"before": {"steps": [triggers.step("script:before")]}}, "skip_before_on_farm": False}
    order: list[str] = []

    class Farm(FarmingRunner):
        def run(self) -> None:
            order.append("farm")
            muting(FarmingRunner)(self.bot, self.text).run()    # the farm's own script mutes too
    run, _, _, _ = make(monkeypatch, tmp_path, runner=Farm)
    scriptable(monkeypatch)
    monkeypatch.setattr(scan_mod, "scan_and_save", stand_in(scan_mod.scan_and_save,
                                                            lambda link, character, game_folder="": (dict(profile), {})))
    talking_links(monkeypatch, order)
    run.run()
    told = [line for line in order if line.startswith("soundmute") or line in ("farm", "keysup")]
    assert told == ["soundmute 6", "soundmute 101", "farm", "soundmute 7", "soundmute 101", "keysup"]
    assert not silencer.script_holds(999) and not silencer.needs_putting_back(999)


@pytest.mark.parametrize("text,refuse", [
    ("sound_mute 7", ""),                           # the script ran to its last line
    ("sound_mute 7\nstop all done", ""),            # it stopped itself
    ("sound_mute 7\nsound_mute 8", "soundmute 8"),  # a mute the game refused: the first one is still in the game
])
def test_a_real_script_in_a_real_run_puts_the_saved_list_back_once_at_the_scripts_end(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str, refuse: str, allow_ignored_failures: None):
    """Both halves together, with nothing stood in for either: the script's own `sound_mute` line and the
    put back of the real script runner, then the run's end (the real _let_go), which adds nothing."""
    settings.update_app({"sound_silencer": [dict(id=101, name="", muted=True)]})
    order: list[str] = []
    run, links, _, _ = make(monkeypatch, tmp_path, text=text, runner=REAL_SCRIPT)
    scriptable(monkeypatch)
    talking_links(monkeypatch, order, refuse)
    run.run()
    assert order.index("soundmute 7") < order.index("soundmute 101") < order.index("keysup")
    assert order.count("soundmute 101") == 1                # (once, by the script: the run's end sends none)
    assert links[0].closed is True
    assert not silencer.script_holds(999) and not silencer.needs_putting_back(999)


def test_a_real_script_that_never_mutes_says_nothing_about_sounds_in_a_real_run(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    settings.update_app({"sound_silencer": [dict(id=101, name="", muted=True)]})
    order: list[str] = []
    run, _, logs, _ = make(monkeypatch, tmp_path, text="say hello", runner=REAL_SCRIPT)
    scriptable(monkeypatch)
    talking_links(monkeypatch, order)
    run.run()
    assert any("script finished" in line for line, _ in logs)       # (the real script did run)
    assert [line for line in order if line.startswith("soundmute")] == []
