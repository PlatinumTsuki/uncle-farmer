"""A script's sound_mute lasts to the end of that script: then the Sound Silencer's saved list goes back,
however the script ended (finished, stop, Stop, an error, a lost connection), and the game is never left half
muted. The script that muted gives it back, the script a Before or After farming step is included: at its own
end, not at the end of the run.

Here the script by itself (a Runner without a Run, and the steps of a list run by triggers.run_stage); what a Run
does around its scripts is in test_run_exit_paths.py, and the Silencer's own state in test_sound_silencer.py."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import as_bot
from test_sounds import SoundBot, SoundLink, status_reply
from unclefarmer import paths, settings, silencer, soundrestore
from unclefarmer.engine import plan, resume, script, triggers
from unclefarmer.engine.bot import Stopped
from unclefarmer.link import AgentError

GAME = 41
BACK = "the Sound Silencer's list is back in the game"
NOT_BACK = "the Sound Silencer's list wasn't put back"


class Game(SoundLink):
    """A connection to a game: its process number, and what a real one does when it breaks (every request
    fails after that, and it says why in `broken`)."""
    pid: int | None = GAME

    def __init__(self, **status: Any):
        super().__init__(**status)
        self.broken: str | None = None
        self.explode = ""           # a request that raises a bug (a plain exception) instead of answering
        self.bad_reply = ""         # a request the agent doesn't understand (an old agent)

    def die(self) -> None:
        self.broken = "closed"

    def json(self, line: str) -> Any:
        if self.broken:
            raise AgentError(self.broken)
        if self.explode and line.startswith(self.explode):
            raise RuntimeError("boom")
        if self.bad_reply and line.startswith(self.bad_reply):
            raise AgentError("bad reply")
        return super().json(line)

    def __enter__(self) -> Game:
        return self

    def __exit__(self, *exc: object) -> None:
        pass


class Bot(SoundBot):
    """A bot that does something at each wait: the player, the game or the clock moving on."""

    def __init__(self, link: Game) -> None:
        super().__init__(link)
        self.on_sleep: Callable[[], None] | None = None

    def sleep(self, seconds: float) -> None:
        super().sleep(seconds)
        if self.on_sleep is not None:
            self.on_sleep()


class Opener:
    """What silencer.AgentLink makes: a new connection to the game, or the error it fails with. By default no
    such game (a Run link that broke with its game)."""

    def __init__(self) -> None:
        self.link: Game | None = None
        self.error = AgentError("no_game")
        self.made = 0

    def __call__(self, pid: int | None = None, **kwargs: Any) -> Game:
        self.made += 1
        if self.link is None:
            raise self.error
        return self.link


@pytest.fixture(autouse=True)
def new_connection(monkeypatch: pytest.MonkeyPatch) -> Opener:
    opener = Opener()
    monkeypatch.setattr(silencer, "AgentLink", opener)
    return opener


def keep(*rows: tuple[int, bool]) -> None:
    """The Silencer's saved list: (sound id, muted)."""
    settings.update_app({"sound_silencer": [dict(id=i, name="", muted=m) for i, m in rows]})


def play(text: str, link: Game | None = None, stop_at: int = 0) -> tuple[Bot, Game]:
    link = link or Game()
    bot = Bot(link)
    bot.stop_at_check = stop_at
    script.Runner(as_bot(bot), text).run()
    return bot, link


def said(bot: SoundBot) -> list[str]:
    return [line for line, _speak in bot.logs]


def untouched() -> bool:
    return not silencer.script_holds(GAME) and not silencer.needs_putting_back(GAME)


# ---------------------------------------------------------------- the ordinary ends
def test_a_script_that_never_mutes_leaves_the_game_alone() -> None:
    keep((101, True))
    bot, link = play("sound_watch 1-5\nsay hello")
    assert link.commands == ["soundwatch 1-5"]          # (not a word to the game about the Silencer's list)
    assert untouched() and not [line for line in said(bot) if "Sound Silencer" in line]


def test_the_saved_list_is_back_when_the_script_ends() -> None:
    keep((101, True), (102, False))
    bot, link = play("sound_mute 7\nwait 1\nsay hello")
    assert link.commands == ["soundmute 7", "soundmute 101"]
    assert untouched()
    assert [(line, speak) for line, speak in bot.logs if "Sound Silencer" in line] == [(BACK, False)]


def test_a_mute_in_a_loop_or_a_sub_is_put_back_once() -> None:
    keep((101, True))
    _bot, link = play("repeat 3\n    sound_mute 7\n    wait 1\nend")
    assert link.commands == ["soundmute 7"] * 3 + ["soundmute 101"]
    _bot, link = play("sub dim\n    sound_mute 8\nend\ncall dim\ncall dim")
    assert link.commands == ["soundmute 8"] * 2 + ["soundmute 101"]


def test_the_saved_list_is_back_when_the_script_stops_itself() -> None:
    keep((101, True))
    bot, link = play("sound_mute 7\nstop all done\nsay never")
    assert link.commands == ["soundmute 7", "soundmute 101"]
    assert "all done" in said(bot)


def test_the_list_comes_back_after_on_stop() -> None:
    keep((101, True))
    _bot, link = play("sound_mute 7\nstop\non_stop\n    sound_mute 9\nend")
    assert link.commands == ["soundmute 7", "soundmute 9", "soundmute 101"]      # the put back is the last word


@pytest.mark.parametrize("saved", [None, [], [(5, False)]], ids=["no list saved", "silencer off", "nothing muted in it"])
def test_nothing_saved_means_the_game_is_unmuted_at_the_end(saved: list[tuple[int, bool]] | None) -> None:
    if saved is not None:
        keep(*saved)
    bot, link = play("sound_mute 7")
    assert link.commands == ["soundmute 7", "soundmute off"]      # the sounds the script muted play again
    assert untouched() and NOT_BACK not in " ".join(said(bot))


def test_the_saved_list_replaces_mute_all_at_the_end() -> None:
    keep((101, True))
    _bot, link = play("sound_mute all\nwait 1")
    assert link.commands == ["soundmute all", "soundmute 101"]


def test_a_resumed_script_takes_the_mute_again_and_gives_it_back() -> None:
    """Carrying on an interrupted run replays the lines that set how it ends - sound_mute among them."""
    keep((101, True))
    link = Game()
    runner = script.Runner(as_bot(Bot(link)), "sound_mute 7\nwait 1\nsay hi")
    runner.resume_from({"path": [{"i": 1}]})
    runner.run()
    assert link.commands == ["soundmute 7", "soundmute 101"]


CARRIED = "sound_mute 7\nwait 1\nsay hi\non_stop\n    sound_mute 9\n    wait 1\nend"


@pytest.mark.parametrize("why", ["end", "stopped"])
def test_a_run_carried_on_inside_on_stop_gives_the_mute_back_too(why: str) -> None:
    """A run cut off while on_stop ran carries on in it (the lines of the script do not run again, but the
    ones that set the mute are read again): it takes the mute again, so its end puts the saved list back,
    whether the lines had ended by themselves or on a Stop (which carrying on raises again)."""
    keep((101, True))
    link = Game()
    runner = script.Runner(as_bot(Bot(link)), CARRIED)
    runner.resume_from({"path": [{"i": 3}], resume.ON_STOP: {"why": why, "upto": 3, "path": [{"i": 0}]}})
    assert runner.carrying_ending
    if why == "stopped":
        with pytest.raises(Stopped):
            runner.run()
    else:
        runner.run()
    assert link.commands == ["soundmute 7", "soundmute 9", "soundmute 101"]
    assert untouched()


def test_a_run_carried_on_inside_on_stop_that_is_stopped_still_puts_the_list_back(new_connection: Opener) -> None:
    keep((101, True))
    link, fresh = Game(), Game()
    new_connection.link = fresh
    bot = Bot(link)
    bot.stop_at_check = 2                       # the first line of on_stop
    runner = script.Runner(as_bot(bot), CARRIED)
    runner.resume_from({"path": [{"i": 3}], resume.ON_STOP: {"why": "end", "upto": 3, "path": [{"i": 0}]}})
    with pytest.raises(Stopped):
        runner.run()
    assert link.commands == ["soundmute 7"]
    assert fresh.commands == ["soundmute 101"]
    assert untouched()


# ---------------------------------------------------------------- Stop, errors, a Stop in on_stop
def test_the_saved_list_is_back_after_stop(new_connection: Opener) -> None:
    keep((101, True))
    link, fresh = Game(), Game()
    new_connection.link = fresh
    bot = Bot(link)
    bot.stop_at_check = 2
    with pytest.raises(Stopped, match="^stopped$"):             # the Stop passes as it was
        script.Runner(as_bot(bot), "sound_mute 7\nwait 1\nwait 1").run()
    assert link.commands == ["soundmute 7"]
    assert fresh.commands == ["soundmute 101"]      # after a Stop the new connection comes first: the app waits seconds only
    assert untouched()


def test_after_stop_the_runs_own_link_still_serves_when_a_new_connection_is_refused(new_connection: Opener) -> None:
    keep((101, True))
    new_connection.error = AgentError("refused")
    bot = Bot(Game())
    bot.stop_at_check = 2
    with pytest.raises(Stopped):
        script.Runner(as_bot(bot), "sound_mute 7\nwait 1\nwait 1").run()
    assert bot.a.commands == ["soundmute 7", "soundmute 101"]


def test_stop_skips_on_stop_but_not_the_put_back(new_connection: Opener) -> None:
    keep((101, True))
    link, fresh = Game(), Game()
    new_connection.link = fresh
    bot = Bot(link)
    bot.stop_at_check = 2
    with pytest.raises(Stopped):
        script.Runner(as_bot(bot), "sound_mute 7\nwait 1\non_stop\n    sound_mute 9\nend").run()
    assert link.commands == ["soundmute 7"] and fresh.commands == ["soundmute 101"]      # on_stop never ran


def test_stop_inside_on_stop_still_puts_back(new_connection: Opener) -> None:
    keep((101, True))
    link, fresh = Game(), Game()
    new_connection.link = fresh
    bot = Bot(link)
    bot.stop_at_check = 3                       # the first line of on_stop
    with pytest.raises(Stopped):
        script.Runner(as_bot(bot), "sound_mute 7\nstop\non_stop\n    wait 1\n    sound_mute 9\nend").run()
    assert link.commands == ["soundmute 7"] and fresh.commands == ["soundmute 101"]
    assert untouched()


def test_the_saved_list_is_back_after_an_error_that_stops_the_script() -> None:
    keep((101, True))
    link = Game()
    with pytest.raises(Stopped, match="division by zero"):
        script.Runner(as_bot(Bot(link)), "sound_mute 7\nset a = 1 / 0").run()
    assert [line for line in link.commands if line.startswith("sound")] == ["soundmute 7", "soundmute 101"]


def test_the_saved_list_is_back_after_a_bug_and_the_bug_is_what_is_raised() -> None:
    keep((101, True))
    link = Game()
    link.explode = "sounds"
    with pytest.raises(RuntimeError, match="^boom$"):
        script.Runner(as_bot(Bot(link)), "sound_mute 7\nsound_wait 7").run()
    assert link.commands[-1] == "soundmute 101" and untouched()


def test_a_failed_mute_command_is_still_put_back(new_connection: Opener) -> None:
    """The game is held before the request goes: one that fails half way may have been taken."""
    keep((101, True))
    link, fresh = Game(), Game()
    link.die()
    new_connection.link = fresh
    with pytest.raises(Stopped, match="closed"):
        script.Runner(as_bot(Bot(link)), "sound_mute 7").run()
    assert fresh.commands == ["soundmute 101"] and untouched()


def test_an_agent_without_sound_controls_stops_the_script_and_leaves_the_game_to_the_restore() -> None:
    link = Game()
    link.bad_reply = "soundmute"
    keep((101, True))
    bot = Bot(link)
    with pytest.raises(Stopped, match="updated game agent"):
        script.Runner(as_bot(bot), "sound_mute 7").run()
    assert silencer.needs_putting_back(GAME) and not silencer.script_holds(GAME)
    assert any(NOT_BACK in line for line in said(bot))


# ---------------------------------------------------------------- the connection and the game
def test_a_broken_link_is_replaced_by_a_fresh_one_to_put_back(new_connection: Opener) -> None:
    keep((101, True))
    link, fresh = Game(), Game()
    new_connection.link = fresh
    bot = Bot(link)
    bot.on_sleep = link.die
    script.Runner(as_bot(bot), "sound_mute 7\nwait 1").run()
    assert link.commands == ["soundmute 7"] and fresh.commands == ["soundmute 101"]
    assert untouched() and BACK in said(bot)


def test_a_game_that_is_gone_has_nothing_to_put_back() -> None:
    keep((101, True))
    link = Game()
    bot = Bot(link)
    bot.on_sleep = link.die                     # (no such game any more: the opener says no_game)
    script.Runner(as_bot(bot), "sound_mute 7\nwait 1").run()
    assert untouched() and silencer.stale_games() == []         # its list went with it: nothing to try again
    assert not [line for line in said(bot) if "Sound Silencer" in line]


def test_a_failed_put_back_is_logged_marked_stale_and_hides_nothing(new_connection: Opener) -> None:
    keep((101, True))
    new_connection.error = AgentError("refused")
    link = Game()
    bot = Bot(link)
    bot.on_sleep = link.die
    bot.stop_at_check = 3
    with pytest.raises(Stopped, match="^stopped$"):                 # the script's own end, as it was
        script.Runner(as_bot(bot), "sound_mute 7\nwait 1\nwait 1").run()
    assert silencer.needs_putting_back(GAME) and not silencer.script_holds(GAME)
    assert any(line.startswith(NOT_BACK) for line in said(bot))


def test_a_game_that_answered_is_not_asked_again_over_a_new_connection(new_connection: Opener) -> None:
    """An observer that isn't hooked is the game's answer: another connection would hear the same."""
    keep((101, True))
    new_connection.link = Game()
    link = Game()
    bot = Bot(link)

    def unhook() -> None:
        link.status = status_reply(hooked=False, reason="no hook")
    bot.on_sleep = unhook
    script.Runner(as_bot(bot), "sound_mute 7\nwait 1").run()
    assert link.commands == ["soundmute 7", "soundmute 101"] and new_connection.made == 0
    assert silencer.needs_putting_back(GAME)


def test_a_link_without_a_pid_is_still_put_back() -> None:
    keep((101, True))

    class Anonymous(Game):
        pid = None
    link = Anonymous()
    _bot, link = play("sound_mute 7", link)
    assert link.commands == ["soundmute 7", "soundmute 101"]
    assert not silencer.script_holds(None) and not silencer.needs_putting_back(None)


# ---------------------------------------------------------------- the saved list that cannot be read
def test_an_unreadable_saved_list_is_never_taken_for_empty_at_the_end(monkeypatch: pytest.MonkeyPatch) -> None:
    keep((101, True))
    real_load = silencer.load

    def busy(strict: bool = False) -> Any:
        raise PermissionError("in use by another program")
    monkeypatch.setattr(silencer, "load", busy)
    bot, link = play("sound_mute 7")
    assert link.commands == ["soundmute 7"]                     # not "off": the list is not known to be empty
    assert silencer.needs_putting_back(GAME) and not silencer.script_holds(GAME)
    assert any(line.startswith(NOT_BACK) and "in use" in line for line in said(bot))
    monkeypatch.setattr(silencer, "load", real_load)            # readable again: the automatic restore gives it
    assert restore_once(monkeypatch, link) == [GAME]
    assert link.commands == ["soundmute 7", "soundmute 101"] and untouched()


def restore_once(monkeypatch: pytest.MonkeyPatch, link: Game) -> list[int]:
    """One pass of the automatic restore over this game; the game numbers it opened a connection to."""
    opened: list[int] = []

    class Now:
        def __init__(self, target: Callable[[], None], **kwargs: Any) -> None:
            self.target = target

        def start(self) -> None:
            self.target()

    class Ask:
        def __init__(self, pid: int, **kwargs: Any) -> None:
            self.pid = pid

        def __enter__(self) -> Game:
            opened.append(self.pid)
            return link

        def __exit__(self, *exc: object) -> None:
            pass
    monkeypatch.setattr(soundrestore.threading, "Thread", Now)
    monkeypatch.setattr(soundrestore, "AgentLink", Ask)
    soundrestore.SoundRestore().sync([link.pid or 0])
    return opened


# ---------------------------------------------------------------- the script is master while it runs
def test_a_script_that_unmutes_itself_stays_master_until_it_ends() -> None:
    keep((101, True))
    link = Game()
    bot = Bot(link)
    seen: list[tuple[bool, bool]] = []
    other = [dict(id=102, name="", muted=True)]

    def player_saves() -> None:
        held = silencer.script_holds(GAME)
        seen.append((held, silencer.save(other, link, pid=GAME)))
    bot.on_sleep = player_saves
    script.Runner(as_bot(bot), "sound_mute 7\nwait 1\nsound_mute off\nwait 1\nsound_mute all\nwait 1").run()
    assert seen == [(True, False)] * 3                      # the Silencer's Save kept the list and did not apply it
    # (the saved list's own words never went to the game in between; the script's own did)
    assert link.commands == ["soundmute 7", "soundmute off", "soundmute all", "soundmute 102"]
    assert silencer.load() == [dict(id=102, name="", muted=True)]       # the new list is the one that went back
    assert untouched()


def test_a_script_on_one_game_does_not_hold_another() -> None:
    keep((101, True))
    one, two = Game(), Game()
    two.pid = GAME + 1
    bot = Bot(one)
    seen: list[tuple[bool, bool]] = []

    def player_saves() -> None:
        seen.append((silencer.save([dict(id=5, name="", muted=True)], two, pid=GAME + 1),
                     silencer.save([dict(id=5, name="", muted=True)], one, pid=GAME)))
    bot.on_sleep = player_saves
    script.Runner(as_bot(bot), "sound_mute 7\nwait 1").run()
    assert seen == [(True, False)] and two.commands == ["soundmute 5"]
    assert one.commands == ["soundmute 7", "soundmute 5"]


def test_a_game_lost_in_the_script_leaves_no_trace_for_the_next_game_of_that_number() -> None:
    """The game closed with its list: a new game that takes the number has nothing held or waiting."""
    keep((101, True))
    link = Game()
    bot = Bot(link)
    bot.on_sleep = link.die                                     # the game goes while the script waits...
    with pytest.raises(Stopped, match="closed"):                # ...and the next line finds the connection dead
        script.Runner(as_bot(bot), "sound_mute 7\nwait 1\nsound_mute 8").run()
    assert untouched() and silencer.stale_games() == []         # (the end: no such game any more, nothing to put back)
    newer = Game()
    assert silencer.save([dict(id=5, name="", muted=True)], newer, pid=GAME) is True      # the new game takes its list
    assert newer.commands == ["soundmute 5"]


# ---------------------------------------------------------------- a script used as a Before or After farming step
def listed(stage: str, *names: str) -> dict[str, Any]:
    """A character's profile whose list of that stage has these saved scripts as steps."""
    return {"trigger_sequences": {stage: {"steps": [triggers.step("script:" + name) for name in names]}},
            "skip_before_on_farm": False}


def saved(name: str, text: str) -> None:
    """A saved script (the scripts folder is the test's own)."""
    Path(paths.SCRIPTS, name + ".mwf").write_text(text, encoding="utf-8")


def run_list(bot: Bot, stage: str) -> list[tuple[str, bool]]:
    """The steps of the character's list, one after the other, as a Run does."""
    return triggers.run_stage(as_bot(bot), stage, bot.log, bot.stop_event.is_set)


def test_a_before_step_that_mutes_puts_the_list_back_at_its_own_end() -> None:
    """A script used as a step is a script like any other: the farm that follows hears the saved list."""
    keep((101, True))
    link = Game()
    bot = Bot(link)
    script.Runner(as_bot(bot), "sound_mute 7").run()            # the Before step
    assert link.commands == ["soundmute 7", "soundmute 101"] and untouched()
    script.Runner(as_bot(bot), "wait 1").run()                  # the farm
    assert link.commands == ["soundmute 7", "soundmute 101"]    # (not a word more to the game about sounds)


def test_a_saved_script_step_gives_the_mute_back_when_the_step_ends() -> None:
    keep((101, True))
    saved("quiet", "sound_mute 7\nwait 1\nsay quiet")
    saved("farm", "wait 1")
    link = Game()
    bot = Bot(link)
    bot.p = listed("before", "quiet", "farm")
    held: list[bool] = []
    bot.on_sleep = lambda: held.append(silencer.script_holds(GAME))
    assert run_list(bot, "before") == [("script:quiet", True), ("script:farm", True)]
    assert held == [True, False]                                # held in the step that muted, not in the next one
    assert link.commands == ["soundmute 7", "soundmute 101"] and untouched()


def test_the_farm_hears_the_saved_list_until_its_own_script_mutes() -> None:
    keep((101, True))
    saved("quiet", "sound_mute 7")
    link = Game()
    bot = Bot(link)
    bot.p = listed("before", "quiet")
    heard: list[list[str]] = []
    bot.on_sleep = lambda: heard.append(list(link.commands))
    run_list(bot, "before")                                                 # the Before step
    script.Runner(as_bot(bot), "wait 1\nsound_mute 8\nwait 1").run()        # the farm's own script
    assert heard == [["soundmute 7", "soundmute 101"], ["soundmute 7", "soundmute 101", "soundmute 8"]]
    assert link.commands == ["soundmute 7", "soundmute 101", "soundmute 8", "soundmute 101"] and untouched()


def test_an_after_step_gives_the_mute_back_before_the_next_step() -> None:
    keep((101, True))
    saved("quiet", "sound_mute 9\nwait 1")
    saved("next", "wait 1")
    link = Game()
    bot = Bot(link)
    bot.p = listed("after", "quiet", "next")
    seen: list[tuple[bool, list[str]]] = []
    bot.on_sleep = lambda: seen.append((silencer.script_holds(GAME), list(link.commands)))
    run_list(bot, "after")
    assert seen == [(True, ["soundmute 9"]), (False, ["soundmute 9", "soundmute 101"])]


def test_stop_during_a_before_step_puts_the_list_back_and_nothing_else_is_sent(new_connection: Opener) -> None:
    keep((101, True))
    saved("quiet", "sound_mute 7\nwait 1\nwait 1")
    saved("next", "sound_mute 8")
    link, fresh = Game(), Game()
    new_connection.link = fresh
    bot = Bot(link)
    bot.stop_at_check = 2
    bot.p = listed("before", "quiet", "next")
    with pytest.raises(Stopped):
        run_list(bot, "before")
    assert link.commands == ["soundmute 7"] and fresh.commands == ["soundmute 101"]     # the step that was cut gave it back
    assert untouched()                                                      # (and the step after it never began)


def test_a_save_during_a_step_is_applied_when_the_step_ends() -> None:
    keep((101, True))
    saved("quiet", "sound_mute 7\nwait 1")
    saved("farm", "wait 1")
    link = Game()
    bot = Bot(link)
    bot.p = listed("before", "quiet", "farm")
    other = [dict(id=102, name="", muted=True)]
    seen: list[tuple[bool, bool]] = []
    bot.on_sleep = lambda: seen.append((silencer.script_holds(GAME), silencer.save(other, link, pid=GAME)))
    run_list(bot, "before")
    assert seen == [(True, False), (False, True)]               # kept in the step that muted, applied at once after it
    assert link.commands == ["soundmute 7", "soundmute 102", "soundmute 102"]
    assert silencer.load() == other and untouched()


def test_a_subs_mute_lasts_to_the_end_of_the_script_not_of_the_call() -> None:
    keep((101, True))
    link = Game()
    bot = Bot(link)
    held: list[bool] = []
    bot.on_sleep = lambda: held.append(silencer.script_holds(GAME))
    script.Runner(as_bot(bot), "sub dim\n    sound_mute 8\nend\ncall dim\nwait 1\nwait 1").run()
    assert held == [True, True]                                 # still the script's mute after the call is over
    assert link.commands == ["soundmute 8", "soundmute 101"]


def test_a_mute_set_only_in_on_stop_is_put_back_too() -> None:
    keep((101, True))
    _bot, link = play("say hi\non_stop\n    sound_mute 9\nend")
    assert link.commands == ["soundmute 9", "soundmute 101"] and untouched()


def test_a_script_run_inside_a_script_that_holds_the_game_leaves_the_put_back_to_it() -> None:
    """Nothing in the language starts a script from a script, but a script run while another holds the game
    shares that hold: the one that began it is master of the list, and gives it back."""
    keep((101, True))
    link = Game()
    bot = Bot(link)
    seen: list[tuple[list[str], bool]] = []

    def inner() -> None:
        if not seen:
            script.Runner(as_bot(bot), "sound_mute 8").run()
            seen.append((list(link.commands), silencer.script_holds(GAME)))
    bot.on_sleep = inner
    script.Runner(as_bot(bot), "sound_mute 7\nwait 1\nwait 1").run()
    assert seen == [(["soundmute 7", "soundmute 8"], True)]     # its end gave nothing back: the outer one still holds
    assert link.commands == ["soundmute 7", "soundmute 8", "soundmute 101"] and untouched()


def test_a_script_run_inside_one_that_never_muted_puts_it_back_at_its_own_end() -> None:
    keep((101, True))
    link = Game()
    bot = Bot(link)
    seen: list[tuple[list[str], bool]] = []

    def inner() -> None:
        if not seen:
            script.Runner(as_bot(bot), "sound_mute 8").run()
            seen.append((list(link.commands), silencer.script_holds(GAME)))
    bot.on_sleep = inner
    script.Runner(as_bot(bot), "wait 1\nsay done").run()
    assert seen == [(["soundmute 8", "soundmute 101"], False)]
    assert link.commands == ["soundmute 8", "soundmute 101"]    # (the outer script had nothing to give back)


def test_a_script_that_never_muted_does_not_give_back_what_another_holds() -> None:
    keep((101, True))
    link = Game()
    bot = Bot(link)
    held: list[bool] = []

    def inner() -> None:
        if not held:
            script.Runner(as_bot(bot), "say hello").run()
            held.append(silencer.script_holds(GAME))
    bot.on_sleep = inner
    script.Runner(as_bot(bot), "sound_mute 7\nwait 1").run()
    assert held == [True] and link.commands == ["soundmute 7", "soundmute 101"]


def test_only_the_script_that_began_the_hold_owes_the_put_back_and_only_once() -> None:
    keep((101, True))
    link = Game()
    bot = Bot(link)
    quiet = script.Runner(as_bot(bot), "sound_mute 7\nsound_mute 8")
    plain = script.Runner(as_bot(bot), "say hi")
    assert not quiet.began_mute and not plain.began_mute
    plain.run()
    quiet.run()
    assert not quiet.began_mute and not plain.began_mute        # (a script that ended holds nothing, and owes nothing)
    assert link.commands == ["soundmute 7", "soundmute 8", "soundmute 101"]


def test_a_script_that_mutes_a_stale_game_ends_with_it_settled() -> None:
    """A put back that failed leaves the game waiting for the automatic restore; the next script that mutes
    and ends does the put back itself."""
    keep((101, True))
    link = Game()
    link.bad_reply = "soundmute 101"
    play("sound_mute 7", link)
    assert silencer.needs_putting_back(GAME)
    link.bad_reply = ""
    _bot, link = play("sound_mute 8", link)
    assert link.commands[-2:] == ["soundmute 8", "soundmute 101"] and untouched()


def test_a_plans_script_has_no_sound_line() -> None:
    """A plan run has no mute of its own: only a script written (or saved from a plan) with one has."""
    text = plan.to_script({"name": "Day", "spots": [{"map": 5361}]})
    assert "farm" in text and "sound" not in text


def test_the_advice_to_mute_a_whole_run_is_a_script_that_reads() -> None:
    """The docs say: `sound_mute` at the top of the script that farms, below its `login` line if it has one.
    `login` must stay the first line, so a `sound_mute` written above it is refused."""
    assert script.check("sound_mute 7\nfarm map=best") is None
    assert script.check('login\nsound_mute 7\nfarm map=best') is None
    assert script.check('login "Hero - S1"\nsound_mute 7\nfarm map=best') is None
    assert script.login_target('login "Hero - S1"\nsound_mute 7\nfarm map=best') == "Hero - S1"
    refused = script.check("sound_mute 7\nlogin\nfarm map=best")
    assert refused is not None and "login must be the first command" in refused


def test_a_script_run_by_itself_puts_it_back_at_its_own_end() -> None:
    keep((101, True))
    link = Game()
    bot = Bot(link)
    script.Runner(as_bot(bot), "sound_mute 7").run()
    script.Runner(as_bot(bot), "sound_mute 8").run()
    assert link.commands == ["soundmute 7", "soundmute 101", "soundmute 8", "soundmute 101"]


# ---------------------------------------------------------------- a bug in the put back
def test_a_bug_while_putting_back_never_leaves_the_game_held() -> None:
    """In the tests a carried-on failure is raised (UNCLEFARMER_TESTING): the game is let go all the same."""
    keep((101, True))
    link = Game()
    link.explode = "soundmute 101"
    with pytest.raises(RuntimeError, match="^boom$"):
        play("sound_mute 7", link)
    assert silencer.needs_putting_back(GAME) and not silencer.script_holds(GAME)


def test_a_bug_while_putting_back_is_logged_and_hides_the_scripts_own_end(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UNCLEFARMER_TESTING", raising=False)         # as in the app: carried on
    keep((101, True))
    link = Game()
    link.explode = "soundmute 101"
    bot = Bot(link)
    with pytest.raises(Stopped, match="division by zero"):
        script.Runner(as_bot(bot), "sound_mute 7\nset a = 1 / 0").run()
    assert silencer.needs_putting_back(GAME) and not silencer.script_holds(GAME)
    assert any(line.startswith(NOT_BACK) and "boom" in line for line in said(bot))


# ---------------------------------------------------------------- the files
def test_settings_json_is_untouched_by_a_script_mute() -> None:
    settings.save_app(dict(language="ur", unrelated={"keep": 1}))
    keep((101, True))
    path = Path(settings.paths.SETTINGS)
    before = path.read_bytes()
    play("sound_mute 7\nwait 1")
    assert path.read_bytes() == before
    app = settings.load_app()
    assert app["language"] == "ur" and app["unrelated"] == {"keep": 1}
