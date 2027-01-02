"""Runs a script on its own thread, with its own connection to the game.

The agent releases every key a connection held when that connection closes, so even a crash here
can't leave the character walking.

Several runs can go at once, one per game client (each has its own pid, connection and Bot). They
share the day's log file; applog serialises the writes.
"""

from __future__ import annotations

import copy
import datetime as dt
import errno
import threading
import time
from collections.abc import Callable
from typing import Any, NoReturn, cast

from .. import applog, atlas, daily, gameinstall, phrases, scan, settings, stats, trust
from ..clock import CLOCK, Clock, clock_for
from ..errors import carry_on
from ..i18n import _, N_
from ..link import agents, AgentError, AgentLink, server_name
from . import (activities, bossrange, chain, chores, deadserver, dungeonday, freewalk, hazards, keyboard, keyslots,
               medals, poisonmap, restarts, resume, smith, takeback, talents, teamlead, town, triggers, xpcard)
from .bot import Bot, Respawned, Stopped
from .botparts.base import (AGENT_SHEET, DayOver, GameBroken, GameLost, RestartGame, WrongCharacter, expected_stop,
                            snap_map)
from .botparts.parts import Sighting, Where
from .script import Runner, ScriptError, parse

AGENT_VERSION = 5   # the agent's StateServer.VERSION this app needs (4: dialog, target; 5: typing quantities)
AGENT_SPEECH = 14   # from here the agent can silence the game and reads the own-HP key's answer
AGENT_POINTS = 24   # from here the agent reads the accumulation-points key's answer (rage, marks, combos; 22-23 dropped its request)
AGENT_TEAM = phrases.SET_AGENT  # also reads teammates' positions ("/6")
AGENT_GUARD = 26    # from here the agent can ignore the player's own Shift/Ctrl/Alt while a run drives the game
AGENT_STATE = 37    # from here `mem state` gives the lean map+self+entities snapshot, without bag/slots/modes/ui
AGENT_KEYS = 38     # from here `keysup` releases only the keys this connection holds, not the whole game's
AGENT_ASK = 39      # from here `ask vitals` / `ask petvitals` get HP and MP from the server without the R key
AGENT_ACT = 40      # from here `use <uid>` uses a bag item and `select <id>` picks the target, no arrow or target keys
AGENT_SLOTS = 46    # from here `slot <n>` presses an attack key through the game's own key method, no keyboard
                    # (45 had it too, but never let the key go: the game then refused every walk)
AGENT_PAGE_SLOTS = 92  # from here `slot` takes 11-20, the second skill page's, with no page turn
AGENT_READY = 92       # from here `gameready` says whether a game just started can take a login
AGENT_SERVER = 58   # from here `server` identifies the live S1/S2 route without a game packet
AGENT_LOGIN = 69    # from here automatic login also selects the profile's saved server
AGENT_RECONNECT = 70 # from here `reconnect <id>` logs a dropped game back in with its saved account
# The runs that end with the Team tab's end gestures (hand the team over, stay in town): the ones that
# farm, and the one tool that fights for real, Dungeons. Not a job of walking, nor an errand, a trigger
# list or any other tool, nor a script with no farm line.
TEAM_AT_END_TOOLS = ("dungeon",)
LOGIN_MOST = 120.0   # seconds one login back may take: the agent's own steps end within about 60
# seconds a login waits for a game just started to be ready for it (its sign-in screen comes after its
# version check), then is tried all the same; and how often that is asked
READY_MOST, READY_LOOK = 120.0, 0.5
# why `gameready` says a game can't take a login yet, for the log in the player's language
NOT_READY = (N_("no game window"), N_("the game is still starting"), N_("the sign-in menu isn't there yet"))
# A scheduled run's login that failed is tried again this long after: its occurrence is written down as
# started, so nothing else would try it again.
SCHEDULED_AGAIN = (60.0, 180.0, 300.0)
# what AutomaticLogin says of a login that no other try gets past (a password the server refuses is told
# apart by its code, takeback.refused)
NO_OTHER_TRY = frozenset(("invalid character id", "invalid saved server", "invalid saved account",
                          "this is not a saved account", "character is not in the account picker"))
CHORE_DEATHS = 3     # deaths during the chores before farming, then the run goes on without them


def chores_at_start(p: dict[str, Any]) -> bool:
    """Does a plan or script of this character do the day's chores before it farms: the box in the
    Daily chores window, or a chores step of the Before farming list?"""
    if chores.config(p).get("before_farming"):
        return True
    try:
        return "chores" in triggers.ticked(p, "before")
    except triggers.TriggerFailed:      # (a list that can't be read: the run that gets to it says so)
        return False


def account_in(pid: int) -> tuple[str, str]:
    """(the saved account, the server) of the character in this game's world; ("", "") when nobody is in it
    (an account only chosen at its sign-in screen) or the game didn't answer. The server is "" when the game
    can't tell it."""
    try:
        with AgentLink(pid=pid, timeout=3.0) as link:
            account = link.json("loginaccount").get("email")
            if isinstance(account, str) and account and link.json("mem self").get("id"):
                return account, server_name(link)
    except (AgentError, OSError):
        pass                    # closing, or busy: it tells nothing
    return "", ""


def _silent_link(e: Exception) -> bool:
    """Did a run end because its own link to the game went silent (no answer in time, the socket broken),
    rather than the game being closed? The game itself may be fine then: a new link is tried before it is
    closed (gui/mainparts/carryon.revive). Never for a file error, which an OSError can also be (a disk
    full while writing names no file)."""
    if isinstance(e, AgentError):
        return str(e) != "no_game"
    return isinstance(e, OSError) and e.filename is None and e.errno != errno.ENOSPC


def same_login(account: str, server: str, other: str, other_server: str) -> bool:
    """Would a login with the one put the other out? The game lets an account in once on each server: a
    character belongs to one server, and two characters of the account on different servers can be in
    together. A server not known on either side counts as the same one."""
    return (bool(account) and account.lower() == other.lower()
            and (not server or not other_server or server == other_server))


def _write_log(line: str) -> None:
    """Every run line to today's log; a broken log must never stop a run (applog says so once)."""
    applog.write(line)


def _write_crash(title: str, character: str | None, destination: str | None = None) -> None:
    """The whole traceback of an unexpected error to the character's own log (destination) or, with
    none or when it can't be written, to logs/errors.log: one line in the window says what happened,
    this says where, so a crash on someone else's PC can be fixed from their logs."""
    applog.crash(title, character or "", destination=destination)


class Run(threading.Thread):
    # set by the window once the run starts (main.py): where it is, what it is, who it follows
    locate: Callable[[str], Where | None] | None
    last_seen: Callable[[str], Sighting | None] | None
    tell: Callable[[str], None] | None
    kind: str = ""          # plan, script, errand, tool or trigger; "" until the window says
    # The player ended this game's program (Shift+Delete, Force-close this game): the window says so itself, so the
    # run's own "stopped: lost the connection to the game" is written down but not spoken as well. Set by the window
    # (gui/mainparts/games.py) before the program is ended, and put back if the game could not be closed.
    closed_by_force: bool = False
    follows: str | None

    def __init__(self, text: str, title: str, pid: int, on_log: Callable[[str, bool, "Run"], None],
                 on_done: Callable[[str, "Run"], None], walk: bool = False, clock: Clock = CLOCK) -> None:
        """on_log(line, speak, run) and on_done(reason, run) are called from this thread.
        walk: the walking assistant - it isn't farming, so the farming day's end doesn't block it,
        it earns no results, and it ends where it arrived, still riding (no end-of-run trip)."""
        super().__init__(daemon=True, name="unclefarmer-run-%d" % pid)
        self.text, self.title, self.pid = text, title, pid
        self.on_log, self.on_done = on_log, on_done
        self.stop_event = threading.Event()
        self.log_path: str | None = None   # bound to the identity read at the start of this run
        self.character: str | None = None   # known once connected; names the run in the log
        self.expected_profile: str | None = None  # explicitly targeted job, checked again on the worker
        self.profile: str | None = None     # the character's own settings key, not merely its display name
        self.tally: stats.Tally | None = None   # what this run earns, readable while it runs
        self.bot: Bot | None = None         # the Bot once running (private message commands reach it here)
        self.link: AgentLink | None = None  # this run's connection to the game, while it runs
        self.muted = False        # this run turned the game's own speech off (the end turns it on again)
        self.speech_mode = "running"  # settings.game_speech_mode for this run's character
        self.speech_choice: str | None = None  # "on"/"off" when the player muted or unmuted this game by hand
        self.ended_by_itself = False  # the run ended on its own (plan done, a stop rule, the daily stop...),
                                      # not by the player's Stop or a lost game: the after-stop action applies
        self.failed = False          # scheduled automation records a failure, not a successful stop
        self.after_stop = "nothing"   # what the app setting said to do then: nothing | close_game | shutdown
        self.before_farming_done = False  # the Character settings' before-farming triggers ran (once a run)
        self.after_farming_done = False   # the Character settings' after-farming triggers ran (once a run)
        self.refused_start: Stopped | None = None   # farming refused before the game was joined: chores first
        # the game day a run with dungeons started on, with the daily stop on (engine/dungeonday.py), and whether
        # it ended on a later one
        self.public_day = ""
        self.crossed_reset = False
        self.schedule: tuple[str, str] | None = None   # (schedule id, occurrence) when a schedule started it
        self.server_waited = 0.0     # seconds a scheduled start waited for the server before it got in
        self.clock = clock
        self.started = self.clock.time()
        self.walk = walk
        self.walk_into_zones = False  # the Walk to window's run: its walk may end inside a danger zone
        # a tool window's Check only: the window's settings it didn't save, read by this run alone
        self.for_now: dict[str, Any] | None = None
        self.home_errand = False      # a message's `home`: it waits at the door of a poisoned map
        self.why = ""                 # why the run ended, as the end will tell it (set as the run closes)
        self.told_why = ""            # a reason the bot already said aloud when the run stopped on it (Stopped.told)
        self.done_called = False      # on_done() has run: it runs once, however the end went
        self.end_failures: list[tuple[str, Exception]] = []   # what failed on the way out (the end goes on regardless)
        # Where this plan or script is (engine/resume.py): kept when the run doesn't end - the game
        # lost or Uncle Farmer closed under it - so the next start can carry on from there.
        self.resume_row: dict[str, Any] | None = None   # set by the window: carry on from this place
        # ... given by the character chain to a row's new try: its place alone, no game was opened for it
        self.place_only = False
        # set by the window: the game a `login` script was started in, when it runs in another one
        self.asked_from: int | None = None
        self.before_places: dict[str, Any] = {}   # the Before farming list's steps, for a run opened again
        self.game_lost = False       # the game closed, froze or lost our character for good
        # restart_game: the run ended for the window to close the game, open it again and start it anew
        self.restart_asked = False
        self.restart_row: dict[str, Any] | None = None     # ... the place it starts from: its first line
        self.restart_count = (0, 0)                        # ... (this one of the day, at most this many)
        self.lost_connection = False  # ... through its connection to the server (GameLost connection)
        self.link_silent = False      # ... or our own link to the game did: the game itself may be fine
        self.login_refused = 0        # ... the server's reason when no login is to be tried (GameLost refused)
        self.other_character = False  # another character came into the game (WrongCharacter): nothing more there
        self.app_closing = False     # Uncle Farmer is closing under the run: its place is kept
        self.script: Runner | None = None    # the plan or script whose place is kept
        self.place_lock = threading.Lock()
        self.place_done = False      # the run's end has decided about its place: no more saves
        self.talents_back_done = False   # the usual talents were put back (or tried): once a run
        self.medals_back_done = False    # ... and the usual medals
        self.in_chain = False            # a row of Run, Character chain (no after-stop action of its own)
        self.in_transfer = False         # a half of Tools, Arnebia transfer (no after-stop action of its own)
        self.transfer_job: object = None  # ... and which transfer's (gui/mainparts/transfer.py)
        self.drop_spare: float | None = None   # ... its drop time left past the kept time, at its end
        self.safety_stop = False         # it ended on trouble, not on its plan's own end (deaths, potions, gear, HP...)
        self.expected_end = False        # ... though it ended as it was meant to (drop time, the day, a player asked)
        # something failed for a reason of its own (what was done after the farming, a step of a
        # Triggers run): an alarm even when the run ended as it was meant to
        self.trouble = False
        self.stage = ""                  # "after" once the After farming list is under way (kept with the run's place)
        self.after_done: list[str] = []  # the After farming steps that are over, in order (kept with the place)
        self.carried_in_after = False    # carried on from inside the After list: no farming, only what is left of it
        # carried on once the script's own lines were over (inside on_stop, or on the way to the end place
        # after it): no farming and none of the preamble, only what is left of the end
        self.carried_in_on_stop = False
        # the last place kept while the script's own lines ran, and whether the end took one of their Stops
        # for a symptom of a lost game (a dead server, a frozen game; a game found lost at on_stop's very
        # first check counts too, _lost_as_on_stop_began): then it is the place the run carries on from,
        # not the one on_stop kept after it (_body_place_back)
        self.body_row: dict[str, Any] | None = None
        self.symptom = False
        # how the run ended, for a character chain: "" (as the flags say), "done" (its drop time or level
        # rule kept it from farming: nothing more today), "day_over" (the daily stop), "called_away"
        # (come, home), "player" (another character came in, or the game went while paused)
        self.end_kind = ""

    def farmed(self) -> bool:
        """The after-stop action (close the game, shut the PC down) is for the end of farming: a
        plan or script that farmed. A tool (Gem Maker, Enhancer), the walking assistant, `come` or
        `follow`, or a script that never farmed, ends and leaves the game and the PC alone."""
        return getattr(self, "kind", "") not in ("errand", "tool", "trigger") and bool(getattr(self.bot, "farmed", False))

    def _farming_ended(self) -> bool:
        """Is there an end of farming to see to (the After farming list, the usual talents and medals)? It farmed,
        or a run with dungeons skipped its public farming: the list's dungeons are still to do."""
        return self.farmed() or (getattr(self, "kind", "") not in ("errand", "tool", "trigger")
                                 and bool(getattr(self.bot, "public_off", "")))

    def stop(self) -> None:
        self.stop_event.set()

    def guard(self, bot: Bot, finish: bool = True) -> None:
        """The run stopped on its own (stuck, an error, a stop rule): never leave the character
        standing there. Fight back and drink until nothing attacks, then end somewhere safe as a
        finished run does (finish=False: stay where we are, e.g. beside the player who called us).
        A character left to the player in a danger zone is only kept alive where it is. Pressing
        Stop (or losing the game) ends this at once."""
        self._farming_over(bot)     # the daily stop must not cut the way to safety short
        if not self._guard_rounds(bot, finish) and self.end_kind == "stuck":
            self._watch_handed_over(bot)

    def _guard_rounds(self, bot: Bot, finish: bool) -> bool:
        """guard()'s two rounds. True once they did all they could; False when they left the
        character without a whole defend() of its own (stuck in a danger zone, say)."""
        for _round in range(2):
            try:
                bot.defend()
                if finish:
                    bot.finish()
                return True
            except Respawned:
                continue            # died while guarding and came back: guard again from there
            except (GameLost, WrongCharacter) as e:
                self._lost_while_guarding(e)
                return True
            except Exception as e:    # stuck again, or the same bug once more
                if self._handed_over(e):
                    return False        # stuck in a danger zone: nothing walks it from now on
                carry_on(e, "finishing safely")
                if self.stop_event.is_set():
                    return True
                self.log(_("couldn't finish safely: {err}", err=e))
                try:
                    bot.defend()    # finishing failed (stuck again?): at least stay on guard
                    return True
                except (GameLost, WrongCharacter) as e2:
                    self._lost_while_guarding(e2)
                    return True
                except Exception as e2:
                    if not self._handed_over(e2):
                        carry_on(e2, "staying on guard")
                        self.log(_("couldn't stay on guard either: {err}", err=e2))
                    return False
        return False

    def _watch_handed_over(self, bot: Bot) -> None:
        """A character left to the player in a danger zone is still kept alive a while: defend() only
        drinks and heals then, it walks nothing. Again after a death, or after a rule or a request
        that fired meanwhile (a broken piece, `come`); Stop, or the game lost or taken, ends it."""
        self._farming_over(bot)     # the daily stop must not cut it short
        for _round in range(3):
            try:
                bot.defend()
                return
            except Respawned:
                continue
            except (GameLost, GameBroken, WrongCharacter, AgentError, OSError) as e:
                self._lost_at_end(e)
                return
            except Stopped as e:
                if self.stop_event.is_set():
                    return
                if not self._handed_over(e):
                    self.log(str(e))
            except Exception as e:
                carry_on(e, "staying on guard")
                self.log(_("couldn't stay on guard either: {err}", err=e))
                return

    def _handed_over(self, e: Exception) -> bool:
        """The stop of a character that couldn't get out of a danger zone, kept as the run's end."""
        if not isinstance(e, Stopped) or not getattr(e, "stuck_in_zone", False):
            return False
        self._stuck_after(e)
        return True

    def _left_in_zone(self, bot: Bot) -> None:
        """Once guarded, a character still in a danger zone walks out of it, or is the player's: the
        run isn't one that ended by itself, so nothing is closed and no chain goes on, and it is kept
        alive where it is. A game lost or taken meanwhile is noted as on any other stop."""
        if self.stop_event.is_set() or self.game_lost or self.other_character or self.end_kind == "stuck":
            return
        try:
            self._out_or_hand_over(bot)
            if self.end_kind == "stuck":
                self._watch_handed_over(bot)
        except Respawned:
            pass                        # died on the way out: back outside every zone
        except (GameLost, GameBroken, WrongCharacter, AgentError, OSError) as e:
            self._lost_at_end(e)
        except (Stopped, ValueError) as e:
            self.log(str(e), speak=True)     # the game can't be read, nor where the character stands:
            self._stuck_after(e)             # the player's, nothing closed
            self.told_why = self.why         # (said just above)

    def _out_or_hand_over(self, bot: Bot) -> None:
        try:
            hazards.require_out(bot)
            poisonmap.out_after_run(bot)      # (the same off a map poisoned all over)
        except (GameLost, GameBroken, WrongCharacter):
            raise
        except Stopped as e:
            if self.stop_event.is_set() or self._handed_over(e):
                return                  # the player's Stop (where we stand is said), or stuck (said too)
            # the walk out was broken off (a key refused, a death too many...): the character is the
            # player's, unless it got out all the same
            self.log(str(e), speak=True)
            me = bot.me()
            name = hazards.zone_of(bot, float(me["x"]), float(me["y"]))
            if name is None and poisonmap.exposed(bot):
                name = poisonmap.PLACE.name         # (a map poisoned all over has no zone drawn on it)
            if name:
                self._stuck_after(hazards.hand_over(bot, name))

    def _lost_while_guarding(self, e: Stopped) -> None:
        """The game went, or another character came in, while the run ended: noted as if the run
        had stopped on it. Swallowed as any other error, it made the run one that ended by itself:
        the After farming list ran on a game that was gone, the after-stop action closed the game
        (perhaps another player's character now) or shut the PC down, and the run's place, which a
        lost game keeps to carry on from, was cleared."""
        self.failed = True
        if isinstance(e, GameLost):
            self.game_lost = self.symptom = True
            self.lost_connection, self.login_refused = e.connection, e.refused
        else:
            self.other_character = True
            self.end_kind = "player"        # the player's own character came in: a chain stops
        self.log(str(e), speak=not (self.closed_by_force and isinstance(e, GameLost)))

    def log(self, message: str, speak: bool=False) -> None:
        line = "%s  %s" % (time.strftime("%H:%M:%S"), message)
        if self.log_path is not None:
            applog.character(self.log_path, message, who=self.character or "")
        else:
            _write_log("%s  %s: %s" % (line[:8], self.character, message) if self.character else line)
        self.on_log(line, speak, self)

    def run(self) -> None:
        token = applog.agent_version.set(None)
        try:
            self._run()
        finally:
            applog.agent_version.reset(token)

    def _run(self) -> None:
        """Connect, set up, run the plan or script, and whatever ends it, end it well: one step per
        method below. self.link and self.muted hold what the end has to undo even when the start
        failed half way (self.bot is None until the Bot exists)."""
        reason = _("finished")
        app = settings.load_app()
        try:
            bot = self._start(app)
            applog.agent_version.set(getattr(bot, "agent_version", 0) or None)
            reason = self._play(bot) or reason
        except GameBroken as e:
            # The game is frozen: guarding or walking on would only look stuck, and closing the game
            # or the PC as if farming had ended hides what happened. The player restarts the game.
            reason = str(e)
            self.failed = True
            self.game_lost = self.symptom = True
        except triggers.TriggerFailed as e:
            reason = str(e)
            self.failed = True
            self.expected_end = expected_stop(e)    # (the day's stop cut a step that must succeed)
        except WrongCharacter as e:
            # nothing more in this game: its character isn't ours (no guarding, no end place, no
            # carrying on later, no opening the game again)
            reason = str(e)
            self.failed = True
            self.other_character = True
            self.end_kind = "player"         # the player's own character came in: the game is theirs
            self.log(reason, speak=True)
        except RestartGame as e:
            reason = str(e)
            self.restart_asked = True        # the window closes the game and starts the script again
        except Stopped as e:
            self.safety_stop = not getattr(e, "plan_rule", False)
            self.expected_end = expected_stop(e)
            self.end_kind = str(getattr(e, "chain_end", "") or "")
            held = bool(getattr(self.bot, "held_inside", False))     # waiting in a dungeon (dungeonhold)
            if not self.end_kind and (getattr(e, "stay", False) or getattr(e, "asked", False) or held):
                self.end_kind = "called_away"          # come, home: a player wants the character
            if getattr(self, "kind", "") in ("tool", "trigger") and not self.stop_event.is_set():
                self.failed = True
            elif self.schedule is not None and self.bot is None and not (self.end_kind or self.stop_event.is_set()):
                self.failed = True      # a scheduled run that never got going (no login, say): its history says error
            reason = self._stopped(e)
        except ScriptError as e:
            reason = str(e)
            self.failed = True
        except AgentError as e:
            self.failed = True
            self.game_lost = True
            self.link_silent = _silent_link(e)
            reason = _("lost the connection to the game") if str(e) != "no_game" else _("the game isn't running with the agent")
        except OSError as e:
            self.failed = True
            self.game_lost = True
            self.link_silent = _silent_link(e)
            reason = _("lost the connection to the game: {err}", err=e)
            if e.filename is not None:
                # a file error (a save refused, a file unreadable), not a socket one: still taken for a
                # lost game, but its traceback is kept so that how often that happens can be told
                _write_crash(self.title, self.character, self.log_path)
        except Exception as e:   # never let the thread die silently
            self.failed = True
            reason = self._crashed(e)
        finally:
            self.why = reason
            try:
                self._closing()
            finally:
                self._end(app, self.why)      # (whatever failed above: the window must hear of the end)

    def _closing(self) -> None:
        """What a run does once it is over, before its end is settled (_end): the game lost while
        paused, farming over, the After farming list, the talents and medals put back. The
        reason the run ended with is self.why, which an After step that failed replaces."""
        self._paused_game_lost()
        if self.for_now is not None:      # however it went: the check is what the player waits for
            self.log(_("Check only: nothing was saved or bought."), speak=True)
        if self.bot is not None:
            self._farming_over(self.bot)
        try:
            try:
                self._after_farming()
                self._talents_back()     # (not after a failed After step: that one is what counts)
            finally:
                self._medals_back()      # (wherever, at no cost: even after one - best effort)
        except triggers.TriggerFailed as e:
            # an After step that had to work didn't: said and recorded, but farming did end by
            # itself, so the after-stop action (close the game, shut the PC down) still runs
            self.why = str(e)
            self.failed = self.trouble = True
            self.log(self.why, speak=True)
        except (Stopped, AgentError, OSError, ValueError) as e:
            self.why = str(e)
            self.failed = self.trouble = not self.stop_event.is_set()
            self.ended_by_itself = False
        except Exception as e:
            self.why = self._crashed(e)
            self.failed = self.trouble = True
            self.ended_by_itself = False
        self._note_the_reset()
        self.drop_spare = self._drop_spare()

    def _note_the_reset(self) -> None:
        """A run with dungeons that they took past the reset, whether or not a public line met the day's limit:
        its day is over, as the daily stop would have had it (a character chain farms nothing more). A run that
        stopped for safety keeps its own end, so that its alarm still rings (crossed_reset tells the chain)."""
        self.crossed_reset = (dungeonday.on(self.bot) and bool(self.public_day)
                              and daily.game_day() != self.public_day)
        if (self.crossed_reset and not self.game_lost and not self.safety_stop
                and self.end_kind in ("", "done", "refused")):
            self.end_kind = "day_over"

    def _drop_spare(self) -> float | None:
        """A character chain's row that ended by itself: the drop time it left past the time kept
        (seconds), so a plan that ended early (its own stop_when rule, or its end) is done again later;
        None when not known, not asked, or when the run was stopped for safety: the character that died
        too often or ran out of potions isn't sent back to the same place."""
        bot = self.bot
        if not getattr(self, "in_chain", False) or bot is None or not self.ended_by_itself or not self.farmed():
            return None
        if getattr(bot, "public_off", "") == dungeonday.DAY or getattr(self, "crossed_reset", False):
            return None                 # the day's farming is over: done, as a run the daily stop ended
        if self.safety_stop:
            return None                 # stopped for safety (deaths, potions, gear...): not "its plan ended early"
        paused = getattr(bot, "paused", None)
        if self.game_lost or (paused is not None and paused.is_set()):
            return None                 # (a read now would wait out the pause, or a whole reconnect)
        try:
            got = bot.drop_to_farm(bot.refresh_sheet(force=True) or {})
        except Exception:               # the game gone at the end: the row counts as done
            return None
        return None if got is None else float(got[1])

    def _paused_game_lost(self) -> None:
        """A run paused when its game went (closed, logged out): the player had the game, so it is
        neither opened again nor carried on later. Live 2026-11-24: a paused run's game closed by
        the player came back logged in as that run's character, over the one the player wanted."""
        paused = getattr(self.bot, "paused", None)
        if self.game_lost and paused is not None and paused.is_set():
            self.game_lost = False
            self.failed = True
            self.end_kind = "player"
            self.log(_("the game went while the run was paused: it isn't opened again or carried on"))

    # ---------------------------------------------------------------- starting
    def _start(self, app: dict[str, Any]) -> Bot:
        """The game connected and checked, the character scanned, the keys armed: the Bot, set up."""
        day_end, blocked, refusal = self._day_at_start(app)
        character: str
        link = self.link = AgentLink(pid=self.pid)
        version = link.send("version")
        agent = int(version.split()[1]) if version.startswith("mwagent ") else 0
        if agent < AGENT_VERSION:
            raise Stopped(_("the game is running an older Uncle Farmer agent - restart Mist World so it loads "
                            "the new one"))
        snap = link.json("mem state" if agent >= AGENT_STATE else "mem")
        if not snap.get("ok") and self.expected_profile and self.kind == "errand":
            raise WrongCharacter(_("The character signed out before the job started."))
        if not snap.get("ok"):
            refusal = self._refuse_before_login(refusal)
        if not snap.get("ok") and self.profile:
            try:
                self._login_saved_character(link, agent)
            except Stopped:
                # carrying on in a game opened for it: a login that fails is the game lost again
                # (the window opens it once more, up to resume.RESTARTS_MOST times a day)
                self.game_lost = self._opened_again() and not self.stop_event.is_set()
                raise
            snap = link.json("mem state" if agent >= AGENT_STATE else "mem")
        if not snap.get("ok"):
            raise Stopped(snap.get("error") or _("log in to a character first"))
        character = self.character = snap["self"]["name"]
        server = server_name(link) if agent >= AGENT_SERVER else ""
        entity_id = snap["self"].get("id")
        observed = settings.live_profile(character, entity_id, server)
        if self.expected_profile and not settings.is_profile_of(observed, self.expected_profile):
            raise WrongCharacter(_("The logged-in character changed before the job started."))
        # (after that check: no log file is made for a character the job was not meant for)
        self.log_path = applog.character_path(server, entity_id, character, snap["self"].get("class"))
        applog.ensure_character(self.log_path, agent=agent)
        if not server and agent >= AGENT_SERVER:
            self._note_unknown_server(link, observed)
        if self._keyboard_errand() and self.profile and not settings.is_profile_of(observed, self.profile):
            raise Stopped(_("Select the same character before applying the keyboard profile."))
        if self.chain_gathering() and self.profile and not settings.is_profile_of(observed, self.profile):
            raise WrongCharacter(_("{other} is logged in now, not {name}: the run stops rather than farming as the "
                                   "wrong character", other=character, name=settings.profile_display(self.profile)))
        # The Games list may already know this client's server.  Keep that confirmed identity if
        # one server lookup briefly fails while starting the run.
        self.profile = settings.run_key(self.profile, observed)
        applog.thread("run %d %s" % (self.pid, character))
        profile, found = self._profile(link, self.profile)
        if self.for_now:
            settings.set_for_now(profile, self.for_now)      # (no save of the run writes these)
        if self.log_path is None and found.get("id") == entity_id and found.get("name") == character:
            self.log_path = applog.character_path(server, entity_id, character, found.get("class"))
            applog.ensure_character(self.log_path, agent=agent)
        day_end, mixed, day_off = self._day_of_run(app, profile, snap_map(snap), day_end, blocked, refusal)
        guard = self._arm(link, agent, profile, app)
        self.log(_("starting {what} as {name}", what=self.title, name=character), speak=True)
        bot = self._make_bot(link, profile, agent, guard, day_end, app)
        if mixed:
            self._start_with_dungeons(bot, day_off)
        self._set_up(bot, snap, profile, found, agent, app)
        if not mixed and self.refused_start is None and self._farms_dungeons_only(profile, snap_map(snap)):
            self._hold_the_room(bot, app)     # (after the set-up: the farms have no stop time to count down to)
        return bot

    def _day_at_start(self, app: dict[str, Any]) -> tuple[dt.datetime | None, str | None, Stopped | None]:
        """(today's stop, why the day's farming is over, the refusal still to decide on) before the game is joined.
        Only killing monsters on public maps spends the drop time: a run with no farm line (a tool, Dungeons,
        gathering) isn't held to the daily stop; a trigger list's steps are, each one that farms (farming_window).
        A run refused at once is refused here. One that may have dungeons to do is decided on once the map is
        known (a farm line without one may be in a dungeon): they are done, its public farming skipped."""
        day_end, blocked = daily.plan(app) if not self.walk and self._farms_in_public() else (None, None)
        if blocked and self._carrying_on_after_list():     # (what is left of the After list farms nothing here)
            blocked = None
        if not blocked:
            return day_end, None, None
        refusal = Stopped(_("the day's farming is over - the drop time resets at {reset}; start again "
                            "after that", reset=blocked))
        refusal.chain_end = "day_over"           # a character chain ends there (Run, Character chain)
        if self._may_have_dungeons():
            return day_end, blocked, refusal
        self._refuse_for_the_day(refusal)
        return day_end, blocked, None

    def _refuse_before_login(self, refusal: Stopped | None) -> Stopped | None:
        """Nobody is logged in: a run that is refused is refused without logging in, unless it surely has dungeons
        to do. The refusal still to decide on."""
        if refusal is None or self._may_have_dungeons(certain=True):
            return refusal
        self._refuse_for_the_day(refusal)
        return None

    def _day_of_run(self, app: dict[str, Any], profile: dict[str, Any], here: int | None,
                    day_end: dt.datetime | None, blocked: str | None,
                    refusal: Stopped | None) -> tuple[dt.datetime | None, bool, bool]:
        """(the stop its farming is held to, dungeons and public farming both, that farming already over), once the
        character and the map are known. With both, the day's limits skip the public farming only
        (engine/dungeonday.py); without, a refusal still to decide on (_day_at_start) is decided."""
        if self.refused_start is not None or not all(self._dungeon_work(profile, here)):
            if refusal is not None:
                self._refuse_for_the_day(refusal)
            return day_end, False, False
        if day_end is None or self._carrying_on_after_list():
            day_end, blocked = daily.plan(app)
        off = bool(blocked) or (day_end is not None and self.clock.time() >= day_end.timestamp())
        return (None if off else day_end), True, off

    def _start_with_dungeons(self, bot: Bot, day_off: bool) -> None:
        """A run with dungeons and public farming both (engine/dungeonday.py)."""
        bot.dungeons_too = True
        bot.daily_done = True                    # held off but around what spends drop time (dungeonday.armed)
        self.public_day = daily.game_day() if daily.stop_clock(settings.load_app()) else ""
        if day_off:
            bot.public_off = dungeonday.DAY
            dungeonday.say(bot)

    def _farms_dungeons_only(self, p: dict[str, Any], here: int | None) -> bool:
        """A run with farm lines, all on confirmed dungeons: those are held to neither the drop time nor the daily
        stop, but the secret room visits a farm makes (its chores, a share, practice out of potions) are."""
        dungeons, public = self._dungeon_work(p, here)
        if public or not dungeons or getattr(self, "kind", "") == "trigger" or self._carrying_on_after_list():
            return False
        try:
            main, subs, on_stop = parse(self.text)
        except (ScriptError, ValueError):
            return False
        return any(node.kind == "farm" for node in dungeonday.every([*main, *on_stop], subs))

    def _hold_the_room(self, bot: Bot, app: dict[str, Any]) -> None:
        """A run that farms dungeons only (_farms_dungeons_only): held as one with dungeons and public farming,
        so that the stop and the drop time hold the secret room. It has no public farming to speak of."""
        day_end, blocked = daily.plan(app)
        self._start_with_dungeons(bot, False)
        bot.public_said = True
        if blocked:
            bot.public_off = dungeonday.DAY
        elif day_end is not None:
            bot.daily_stop_at = day_end.timestamp()
            bot.daily_reset = daily.reset_clock()

    def _refuse_for_the_day(self, refusal: Stopped) -> None:
        """A run that may not farm today: refused at once, or - with the day's chores to do - after them."""
        if not self._chores_despite_refusal():
            raise refusal
        refusal.stay = True                      # the day's chores first, then this (_play)
        self.refused_start = refusal

    def _may_have_dungeons(self, certain: bool = False) -> bool:
        """Asked before the game is joined: has this run dungeons to do (_dungeon_work)? A farm line without a
        map counts as one unless certain."""
        try:
            p = settings.load_profile(self.profile) if self.profile else {}
        except (OSError, ValueError, TypeError):       # (a profile that can't be read)
            return False
        return self._dungeon_work(p, maybe=not certain)[0]

    def _dungeon_work(self, p: dict[str, Any], here: int | None = None, maybe: bool = False) -> tuple[bool, bool]:
        """(has dungeons, farms public maps) of what this run does: its script's lines and the Triggers lists it
        runs (engine/dungeonday.py). here: the map stood on, for a farm line without a map."""
        kind = getattr(self, "kind", "")
        if self.walk or kind in ("errand", "tool"):
            return False, False
        if kind == "trigger":
            return dungeonday.work([], None, p, (self.text,), here, maybe)
        if self._carrying_on_after_list():
            return dungeonday.work([], None, p, ("after",), here, maybe)
        try:
            main, subs, on_stop = parse(self.text)
        except (ScriptError, ValueError):
            return False, False
        lists: tuple[str, ...] = ()
        if triggers.farms(main, subs) and not any(node.kind == "triggers" for node in main):
            lists = ("before", "after")
        if self._carrying_on_on_stop():
            return dungeonday.work(triggers.called_from(on_stop, subs), None, p, lists[1:], here, maybe)
        row = self.resume_row
        if row is not None and row.get("before_done") and row.get("text") == resume.fingerprint(self.text):
            lists = lists[1:]         # (the Before list of the interrupted run isn't done again)
        return dungeonday.work(main + on_stop, subs, p, lists, here, maybe)

    def _farms_in_public(self) -> bool:
        """Does this run farm public maps (a farm line), the only thing that spends drop time? A trigger
        list doesn't by itself, nor Dungeons; a script that can't be read is taken as farming (it fails
        on its own, as before)."""
        kind = getattr(self, "kind", "")
        if kind == "trigger" or (kind == "tool" and self.text.strip() == "dungeon"):
            return False
        try:
            main, subs, on_stop = parse(self.text)
        except (ScriptError, ValueError):
            return True
        if self._carrying_on_on_stop():
            # only what is left of on_stop runs: it spends the drop time only when it, or a sub it calls,
            # farms (else a day's stop passed since would keep the end of the run from being finished)
            return triggers.farms_public(triggers.called_from(on_stop, subs))
        return triggers.farms_public(main + on_stop, subs)

    def _checks_only(self) -> bool:
        """Is this run nothing but "Check only" lines? A script that can't be read isn't."""
        try:
            return triggers.only_checks(*parse(self.text))
        except (ScriptError, ValueError):
            return False

    def _opened_again(self) -> bool:
        """Carrying on in a game opened again for it after its own was lost (or at Uncle Farmer's start):
        never the chain's new try of a row, which only takes its place (place_only)."""
        return self.resume_row is not None and not self.place_only

    def _login_saved_character(self, link: AgentLink, agent: int) -> None:
        """Use this plan's saved account, then wait for the requested character to be selected. A run
        carried on in a game opened again waits for a server that doesn't answer, as it would have in
        its own game: three games opened one after the other on a server that was down ended the run.
        So does a scheduled run. Its login that fails otherwise is tried a few times more
        (SCHEDULED_AGAIN), also once the server is back: nobody is there to press Start again."""
        scheduled = self.schedule is not None and self.resume_row is None
        away: restarts.Outage | None = None
        began = time.time()
        # (as _start: only those end with the day; one with dungeons to do doesn't)
        farms = not self.walk and self._farms_in_public() and not self._may_have_dungeons(certain=True)
        stop_at = daily.plan(settings.load_app())[0] if farms and self.schedule is not None else None
        later = list(SCHEDULED_AGAIN)
        tried = False                                          # (a scheduled run's, once a try has failed)
        said_busy = False
        try:
            while True:
                busy = False
                try:
                    if away is not None and self.resume_row is not None and self._ours_has_it():
                        # (carried on, the server away meanwhile: another of our characters may have taken the
                        # account since - it is waited for, never put out)
                        busy = True
                        raise Stopped(self._account_elsewhere())
                    if tried and self._in_by_now(link, agent):
                        break
                    self._login_once(link, agent)
                except Stopped as e:
                    now = time.time()
                    by_hand = not self._opened_again() and self.schedule is None    # (the player is there)
                    if by_hand or self.login_refused or self.stop_event.is_set():
                        raise
                    tried = self.schedule is not None
                    if restarts.undecided(str(e)) and now - began < restarts.UNDER_WAY_MOST:
                        if restarts.sit(10.0, self.stop_event.wait, link):
                            raise Stopped(_("stopped by you")) from e
                        continue
                    if away is None and restarts.no_server(str(e)):
                        away = restarts.Outage(now)
                        away.say(self.log, _("the server doesn't answer: waiting for it to come back"))
                    elif away is not None:
                        away.say(self.log)
                    stuck = away is not None and away.stuck(now, busy or restarts.no_server(str(e)))
                    if scheduled and (away is None or stuck or e.final):
                        # any other failure, before a wait or once the server is back: the few tries
                        self._sit_for_another_try(link, e, later, stop_at)
                        continue
                    if away is None or stuck:
                        raise              # carried on, it is back and the login fails: the game is opened again
                    self._sit_for_the_server(link, away, e, farms, busy, said_busy, stop_at)
                    said_busy = said_busy or busy
                else:
                    break
        finally:
            if away is not None and scheduled:      # (got in or not: the history says how long it waited)
                self.server_waited = time.time() - away.since
        if away is not None and (scheduled or away.no_internet):
            self.log(away.back_words(max(1, round((time.time() - away.since) / 60))), speak=True)

    def _sit_for_the_server(self, link: AgentLink, away: restarts.Outage, failed: Stopped, farms: bool,
                            busy: bool, said: bool, stop_at: dt.datetime | None) -> None:
        """One wait for a server that doesn't answer, until its next try; raised when it is no use any
        more: too long, or the day's farming is over (farms). busy: the try wasn't made, another of our
        games has the account (said: told aloud already). stop_at: a scheduled run's day stop as it was
        when it started."""
        now = time.time()
        day_end = daily.plan(settings.load_app())[0]
        if stop_at is not None and (day_end is None or stop_at < day_end):
            day_end = stop_at           # (one that passed while a try was under way is no new day's)
        if away.over(now):
            self.login_refused = takeback.ELSEWHERE       # opening the game again is no use
            raise Stopped(str(failed) if busy else
                          _("the server didn't come back in {n} hours", n=round(away.MOST / 3600))) from failed
        if farms and day_end is not None and now + away.gap(now) >= day_end.timestamp():
            self.login_refused = takeback.ELSEWHERE
            raise Stopped(str(failed) if busy else
                          _("the server didn't come back, and the day's farming is over")) from failed
        if busy:
            self.log(str(failed), speak=not said)
        else:
            self.log(_("logging back in didn't work: {why}", why=restarts.in_words(str(failed))))
        if restarts.sit(away.gap(now), self.stop_event.wait, link):
            raise Stopped(_("stopped by you")) from failed

    def _sit_for_another_try(self, link: AgentLink, failed: Stopped, later: list[float],
                             stop_at: dt.datetime | None) -> None:
        """A scheduled run's login failed: wait until its next try (later: the waits left, the next one
        taken off). The failure is raised again when none is left, or no try can get past it - or the next
        one would come after the day's stop (stop_at: a run that farms), with nothing left to log in for."""
        if failed.final or not later or stop_at is not None and time.time() + later[0] >= stop_at.timestamp():
            raise failed
        wait = later.pop(0)
        self.log(_("logging in didn't work: {why}. Trying again in {n} min", why=restarts.in_words(str(failed)),
                   n=round(wait / 60)), speak=True)
        if restarts.sit(wait, self.stop_event.wait, link):
            raise Stopped(_("stopped by you")) from failed

    def _in_by_now(self, link: AgentLink, agent: int) -> bool:
        """Before a scheduled run's next try: is somebody in the game by now (a world slow to load, the
        player's own login)? Nothing is logged in over them. Raises while another of our games plays this
        account, which a login would put out."""
        if link.json("mem state" if agent >= AGENT_STATE else "mem").get("ok"):
            return True
        if self._ours_has_it():
            raise Stopped(self._account_elsewhere())
        return False

    def _account_elsewhere(self) -> str:
        return _("{name}'s account is played in another game on this PC",
                 name=settings.profile_display(self.profile or ""))

    def _wait_for_sign_in(self, link: AgentLink, agent: int) -> None:
        """A game just started has its window before its sign-in screen: a login asked then failed on "no
        game window" or "server selector is unavailable". Waited for READY_MOST at most, then the login is
        tried all the same and says what is wrong; at once when the agent can't tell."""
        if agent < AGENT_READY:
            return
        until = self.clock.time() + READY_MOST
        said = False
        while True:
            state = link.json("gameready")
            if not state.get("ok") or state.get("ready") is not False:
                return
            if self.clock.time() >= until:
                why = str(state.get("why") or "?")
                self.log(_("the game still isn't ready after {n} seconds ({why}): trying to log in all the same",
                           n=int(READY_MOST), why=_(why) if why in NOT_READY else why))
                return
            if not said:
                said = True
                self.log(_("waiting for the game to be ready to log in"))
            if self.clock.wait(self.stop_event, READY_LOOK):
                raise Stopped(_("stopped by you"))

    def _login_once(self, link: AgentLink, agent: int) -> None:
        if agent < AGENT_LOGIN:
            raise Stopped(_("the game is running an older Uncle Farmer agent - restart Mist World so it loads "
                            "the new one"), final=True)
        character = self.profile or ""
        email = settings.load_profile(character).get("login_email")
        entity_id, server = settings.profile_id(character), settings.profile_server(character)
        if not isinstance(email, str) or not email or not entity_id or not server:
            raise Stopped(_("the plan's character has no saved account or server. Log in to it once first."),
                          final=True)
        self._wait_for_sign_in(link, agent)
        if link.send("arm") != "armed":
            raise Stopped(_("the game refused the login request"))
        reply = link.json("autologin %s %s %s" % (email, entity_id, server))
        if not reply.get("ok"):
            why = str(reply.get("error") or _("automatic login could not start"))
            raise Stopped(why, final=why in NO_OTHER_TRY)
        self.log(_("starting automatic login"), speak=True)
        while not self.stop_event.wait(0.25):
            state = link.json("autologinstatus")
            if state.get("running"):
                continue
            if state.get("status") == "ready":
                self.log(_("automatic login finished"))
                return
            if agent >= takeback.AGENT_KICKED:
                code = link.json("kicked").get("code")
                no = takeback.refused(code) if isinstance(code, int) else None
                if no is not None:
                    self.login_refused = int(code)
                    raise Stopped(_("the server ended the connection: {why}", why=no))
            why = str(state.get("status") or _("automatic login stopped"))
            raise Stopped(why, final=why in NO_OTHER_TRY)
        raise Stopped(_("stopped by you"))

    def _note_unknown_server(self, link: AgentLink, observed: str) -> None:
        """Say in the log that the game's server wasn't recognised, with what the agent answered (a
        port the bot doesn't know, an error), and which settings the run takes instead."""
        try:
            said = link.send("server").strip()[:120]
        except (AgentError, OSError) as e:
            said = str(e)
        labelled = settings.profile_server(observed)
        if labelled:
            self.log(_("the game's server wasn't recognised (the agent said: {said}); using the settings "
                       "saved for {server}", said=said, server=labelled))
        else:
            self.log(_("the game's server wasn't recognised (the agent said: {said}); the settings are "
                       "kept by the character's id", said=said))

    def _profile(self, link: AgentLink, character: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Every run starts with a fresh scan: skills, keys, potions, beasts, pets -> the profile (a
        character without a profile gets one here). (profile, what the scan found)."""
        try:
            return scan.scan_and_save(link, character, self.game_folder())
        except Exception as e:      # a failed scan must never stop a run; the saved profile still works
            carry_on(e, "scanning the character")
            self.log(_("couldn't scan {name}: {err}", name=settings.profile_display(character), err=e))
            if not settings.has_profile(character):
                self.log(_("{name} has no profile yet - using the default keys. Open Character, Settings to check them.",
                           name=settings.profile_display(character)), speak=True)
            return settings.load_profile(character), {}

    def _arm(self, link: AgentLink, agent: int, profile: dict[str, Any], app: dict[str, Any]) -> str | None:
        """Keys armed, the player's modifiers kept out, the game's own speech off as set. Returns
        the answer to `guardmods on` (None for an agent that can't)."""
        link.send("arm")
        keys = link.send("keys")
        if not keys.startswith("ready"):
            raise Stopped(_("the game's keys can't be used: {why}", why=keys))
        guard: str | None = None
        if agent >= AGENT_GUARD:
            # The player holding Ctrl in another window (NVDA) made the bot's potion key a
            # Ctrl+key hotkey binding: the beast went onto the blue potions' key. The agent
            # now ignores the player's Shift/Ctrl/Alt in this game until this run's link closes.
            guard = link.send("guardmods on")
            if guard != "on":
                self.log(_("couldn't stop your Ctrl/Shift/Alt reaching this game: {why}", why=guard))
        if agent < AGENT_POINTS:
            settings.set_not_saved(profile, "points_key", "")     # an older agent can't read the T key's answer
        if agent < AGENT_SPEECH:
            settings.set_not_saved(profile, "vitals_key", "")     # an older agent can't read the own-HP key's answer
        elif self.speech_mode_for(app, profile) in ("running", "always"):
            self._mute_game(link)
        return guard

    def _mute_game(self, link: AgentLink) -> None:
        """The game's own speech off for the run (kept for its end). "unknown" is a game whose sound isn't
        loaded yet: said, not taken for a game that talks as it was."""
        now = link.send("speech")
        if now == "on":
            self.muted = link.send("speech off") == "off"
            if self.muted:
                self.log(_("the game's own speech is off while the bot runs"))
        elif now == "unknown":
            self.log(_("the game's own speech can't be turned off yet: the game's sound isn't ready"))

    def speech_mode_for(self, app: dict[str, Any], profile: dict[str, Any]) -> str:
        """When this character's game is muted (its own choice, else the app's), kept for the run's
        end. "front": the main window follows the window in front, the run leaves the speech alone."""
        self.speech_mode = settings.game_speech_mode(app, profile)
        return self.speech_mode

    def speech_mode_now(self) -> str:
        """The mode the player has now, for the run's end: it may have changed since the start (Always
        keeps the game muted, the others give the speech back). The start's when it can't be read."""
        try:
            profile = settings.load_profile(self.profile) if self.profile else None
            return settings.game_speech_mode(settings.load_app(), profile)
        except (OSError, ValueError) as e:
            carry_on(e, "reading the game speech mode")
            return self.speech_mode

    def _make_bot(self, link: AgentLink, profile: dict[str, Any], agent: int, guard: str | None,
                  day_end: dt.datetime | None, app: dict[str, Any]) -> Bot:
        bot = Bot(link, profile, self.log, self.stop_event, clock=self.clock)
        bot.agent_version = agent
        bot.player_here = self.walk
        bot.walk_into_zones = self.walk_into_zones
        bot.home_errand = self.home_errand
        bot.keyboard_tool = self._keyboard_errand()     # (from the start: a run stopped while setting up too)
        bot.agent_state = agent >= AGENT_STATE
        bot.agent_keys = agent >= AGENT_KEYS
        bot.agent_ask = agent >= AGENT_ASK
        bot.agent_act = agent >= AGENT_ACT
        bot.agent_sheet = agent >= AGENT_SHEET
        bot.agent_slots = agent >= AGENT_SLOTS and bot.p.get("skills_by_slot", True)
        bot.agent_page_slots = agent >= AGENT_PAGE_SLOTS
        bot.guarding = guard == "on"     # let go while paused: the player may play by hand then
        bot.speech_front = self.speech_mode == "front"      # the window in front decides, a pause leaves speech alone
        if day_end:
            bot.daily_stop_at = day_end.timestamp()
            bot.daily_reset = daily.reset_clock()
            self.log(_("farming stops at {time} at the latest (the drop time resets at {reset})",
                       time=day_end.strftime("%H:%M"), reset=bot.daily_reset))
        bot.character = self.character   # names the game in logs/dialogs.log when several run
        me_id = settings.profile_id(self.profile or "")
        bot.char_id = int(me_id) if me_id else None      # another character in this game ends the run
        bot.profile_key = self.profile   # the daily chores are kept per character, not per name
        if self._checks_only():          # set here: a run that stops while setting up ends as a check too
            bot.check_only, bot.end_place = True, ("check",)     # (an end_at line still has its say)
        name = self.profile or self.character or ""

        def save_profile(data: dict[str, Any]) -> None:
            try:
                settings.save_profile(name, data)
            except OSError as e:
                # what the bot learns (its hearthstone square, a refused place) is a convenience: a save
                # an antivirus or a full disk refuses must not end the run as a game lost (and restart the game)
                applog.write("profile %r not saved: %r" % (name, e), "WARNING")

        bot.save_profile = save_profile
        bot.before_places = self.before_places
        bot.trusted = trust.from_settings(app, settings.profile_server(self.profile or ""))   # entries naming another server don't count
        bot.locate = getattr(self, "locate", None)   # where another of our characters is (follow, come)
        bot.last_seen = getattr(self, "last_seen", None)   # where our games last saw a trusted player
        bot.tell = getattr(self, "tell", None)       # answers the player who asked for this run
        bot.reconnect = lambda: self._reconnect_saved_character(bot, agent)
        bot.after_login = lambda: self._rearm(bot, agent)
        bot.taken_by_us = self._ours_has_it
        freewalk.start(bot)          # (the one place: every plan, script, tool and trip of the run)
        self.bot = bot
        return bot

    def _reconnect_saved_character(self, bot: Bot, agent: int) -> bool:
        link = self.link
        entity_id = settings.profile_id(self.profile or "")
        paused = getattr(bot, "paused", None)
        if (link is None or not entity_id or agent < AGENT_RECONNECT or self.stop_event.is_set()
                or (paused is not None and paused.is_set())):
            return False
        try:
            if link.send("arm") != "armed":
                return False
            email = settings.load_profile(self.profile or "").get("login_email")
            account = [email, settings.profile_server(self.profile or "") or ""] if isinstance(email, str) and email else []
            started = link.json(" ".join(["reconnect", str(entity_id), *account]).rstrip())
            if not started.get("ok"):
                why = str(started.get("error") or "?")
                self._note_server(bot, restarts.no_server(why), why)
                if "still connected" not in why:     # the server only took the character away a while
                    self.log(_("logging back in didn't start: {why}", why=restarts.in_words(why)))
                return False
            looks = int(LOGIN_MOST / 0.25)
            while not self.stop_event.wait(0.25):
                state = link.json("autologinstatus")
                if state.get("running"):
                    looks -= 1
                    if looks > 0:
                        continue
                    state = {"status": _("it never ended ({step})", step=state.get("status") or "?")}
                if state.get("status") != "ready":
                    # why this try failed (the connection refused again, the character never
                    # loaded...): what the next lost connection is understood from
                    self.log(_("logging back in didn't work: {why}", why=restarts.in_words(str(state.get("status") or "?"))))
                    why = str(state.get("status"))
                    self._note_server(bot, looks <= 0 or restarts.no_server(why), why)
                    return False
                bot.__dict__["server_down"] = False
                self._rearm(bot, agent)
                self.log(_("automatic reconnection finished"), speak=True)
                return True
        except (AgentError, OSError, Stopped) as e:
            # (a try that failed with no word of it left six minutes of a run unexplained)
            if not self.stop_event.is_set():
                self.log(_("logging back in didn't work: {why}", why=e))
            return False
        return False

    @staticmethod
    def _note_server(bot: Bot, down: bool, why: str) -> None:
        """What a failed login says about the server; nothing new while the player's own was under way."""
        if not restarts.undecided(why):
            bot.__dict__["server_down"] = down

    def _ours_has_it(self) -> bool:
        """Is this character's account played in another game on this PC, on its server? That login was
        ours (the player's, or another run's): taking it back would have our own games put each other out."""
        email = settings.load_profile(self.profile or "").get("login_email")
        if not isinstance(email, str) or not email:
            return False
        server = settings.profile_server(self.profile or "")
        return any(same_login(email, server, *account_in(pid)) for _port, pid, _secret in agents() if pid != self.pid)

    def _rearm(self, bot: Bot, agent: int) -> None:
        """Back in the game after a reconnect or a wait: nothing held, the keys armed, the player's
        modifiers kept out and the game's speech off again, as at the start."""
        link = self.link
        if link is None:
            return
        link.send("keysup")
        bot.held.clear()
        bot.guarding = self._arm(link, agent, bot.p, settings.load_app()) == "on"
        bot.speech_front = self.speech_mode == "front"      # read again with the settings: the mode may have changed

    def _set_up(self, bot: Bot, snap: dict[str, Any], profile: dict[str, Any], found: dict[str, Any], agent: int,
                app: dict[str, Any]) -> None:
        """The results, where the run started, max MP, the quick phrases and the keys it needs."""
        if not self.walk:
            if getattr(bot, "agent_sheet", False):
                # the results count contribution and experience from the first sheet they see: a
                # fresh one now, or the first reading comes after the first kills and leaves them out
                bot.ask_sheet(force=True)
            if self.profile:
                stats.adopt_old_file(self.profile)      # its name-only results become its own, once
            bot.tally = self.tally = stats.Tally(self.character or "", self.title, clock=clock_for(bot),
                                                 tool=self._tool(), profile=self.profile)
            bot.tally.keep_going()                        # a crash or a power cut leaves what it earned (stats.recover)
            if getattr(bot, "daily_stop_at", 0.0):
                bot.tally.deadline(bot.daily_stop_at)     # Time remaining counts down to it at the latest
            bot.tally.update(bot, force=True)
            tracker = getattr(bot, "kill_tracker", None)
            if tracker is not None and isinstance(snap.get("self"), dict) and "id" in snap["self"]:
                tracker.start(snap["self"]["id"])         # the clock of the kills read now, not at the first fight
        here: dict[str, Any] = snap.get("self") or {}
        where: dict[str, Any] = snap.get("map", {})
        if where.get("id"):
            bot.start_place = (snap["map"]["id"], int(here.get("x", 0)), int(here.get("y", 0)))
            bot.start_name = snap["map"].get("name")
        sheet: dict[str, Any] = here.get("sheet") or {}
        if profile.get("mp_use", True) and not sheet.get("maxmp"):
            # Max MP is only on the character sheet, and only farming reads it on its own:
            # without it a walk, `come` or `follow` never drank a blue potion.
            bot.refresh_sheet(force=True)
        if self._keyboard_errand():
            bot.phrases = phrases.read(self.game_folder(), here.get("id"))
        else:
            # Useful defaults are filled only on empty slots during normal runs.
            phrases.arrange(bot, self.game_folder(), here.get("id"), found.get("class"), agent >= AGENT_TEAM)
            if not self.walk:
                keyslots.arrange(bot)

    def _keyboard_errand(self) -> bool:
        return (getattr(self, "kind", "") == "errand"
                and self.text.split(maxsplit=1)[:1] == [keyboard.COMMAND])

    def game_folder(self) -> str:
        """This game's own folder (the copy it runs from), else the settings' one."""
        return gameinstall.folder_of(self.pid, settings.load_app().get("game_folder", ""))

    def _tool(self) -> str | None:
        """The job (stats.TOOLS) this run is when it is one from the Tools menu, else None: its
        results are kept apart from farming."""
        if getattr(self, "kind", "") not in ("errand", "tool"):
            return None
        # the first line that is a command, past an `end_at here` (a tool that stays where it ends)
        lines = [ln.strip() for ln in self.text.splitlines() if ln.strip() and not ln.strip().startswith("end_at")]
        words = lines[0].split() if lines else []
        return words[0] if words and words[0] in stats.TOOLS else None

    # ---------------------------------------------------------------- running and stopping
    def _step_trouble(self) -> None:
        """A step of a Triggers run failed for a reason of its own."""
        self.trouble = True

    def _play(self, bot: Bot) -> str | None:
        """The plan or script itself, then the end of a finished run. A reason when not "finished"."""
        self._out_of_danger_at_start(bot)
        kind = getattr(self, "kind", "")
        bot.tool_run = kind in ("errand", "tool") and not self.walk   # (not moved: not moved at the end)
        if kind == "trigger":
            if not triggers.ticked(bot.p, self.text):
                raise triggers.TriggerFailed(_("No enabled triggers are configured for this sequence."))
            results = triggers.run_stage(bot, self.text, self.log, self.stop_event.is_set, self.farming_window,
                                         trouble=self._step_trouble)
            self.failed = any(not success for _job, success in results)
            # every step left unfinished was cut by the day's stop or a player's call: as meant
            self.expected_end = self.failed and not self.trouble
            self.ended_by_itself = not self.stop_event.is_set()
            return _("Trigger sequence completed with failures.") if self.failed else None
        if self.refused_start is not None:   # (before the script is taken: a place kept earlier stays)
            self._chores_then_refuse(bot, self.refused_start)
        text = self.text
        if kind == "tool" and text.strip() == "dungeon":
            from . import dungeon
            text = dungeon.script(dungeon.config(bot.p))  # preserve the tool's saved ending place too
        script = Runner(bot, text)          # read first: a script that doesn't parse does nothing
        script.main_run = True              # (a run that could farm nothing of it stops as refused)
        script.restart_hook = self.allow_restart
        self._take_place(script)
        if self.carried_in_after:
            # cut off inside the After farming list: the farming and the way to its end were done, only
            # the rest of the list is left (run_stage skips the steps that were over)
            bot.farmed = True
            self.before_farming_done = True
            self._keep_place()
            self.ended_by_itself = True
            return None
        self._tell_close_fighter(bot, script)
        if getattr(script, "own_lists", False):     # (a test's stand-in runner has none)
            # `triggers off` (Run, Autopilot's script of the day): its steps are written into it
            self.before_farming_done = self.after_farming_done = True
        if self.carried_in_on_stop:
            # cut off once the script's own lines were over: the farming is done, none of the preamble comes again
            self._carry_on_stop_state(bot, script)
        # (nothing but "Check only" lines: none of a run's preamble, a "dungeon check" counted as farming)
        elif kind not in ("errand", "tool") and not self.walk and not getattr(bot, "check_only", False):
            self._before_the_script(bot, script)
        bot.team_at_end = self._team_at_end(script)
        self._keep_place()
        script.run()
        if self.walk:
            # stay there, on the beast - but a walk that gave up (travel.walk_gave_up) is no arrival
            return getattr(bot, "short_walk", "") or _("arrived")
        for _try in range(3):
            try:
                bot.finish()      # a finished run ends off the beast, on a map where no monsters spawn
                break
            except Respawned:     # died or pulled back on the way: go on from there
                continue
        self.ended_by_itself = True
        return None

    def _tell_close_fighter(self, bot: Bot, script: Runner) -> None:
        """"Keep my distance while fighting a boss" (engine/bossrange): at the start of a run that fights
        (a farm, a dungeon, a follow), a character that fights from close by hears it changes nothing.
        A follower that only heals keeps it all the same (a melee class aside)."""
        p: dict[str, Any] = getattr(bot, "p", None) or {}
        if self.walk or getattr(bot, "check_only", False) or not p.get("boss_fight_keep"):
            return
        if triggers.farms(script.main, script.subs):
            bossrange.tell_close_fighter(bot)
        elif triggers.farms_public(script.main, script.subs):     # (a follow, and no farm line)
            roles = triggers.follow_roles(script.main, script.subs, str(p.get("follow_role", "both")))
            bossrange.tell_close_fighter(bot, healing=roles == {"heal"})

    def _before_the_script(self, bot: Bot, script: Runner) -> None:
        """What a plan or script does before its own lines: for one that farms, the Team tab's start,
        the Before farming list, the talents and medals; then the day's chores. Farming refused right
        at the start (the drop time, the next level): the chores all the same, then the refusal."""
        if triggers.farms(script.main, script.subs):
            bot.team_at_end = True         # the Team tab's end, for the runs its start is for
            try:
                here = bot.map_id() if dungeonday.on(bot) else None
                self._level_first(bot, script.main, triggers.farms_public(script.main, script.subs, here))
            except Stopped as e:
                # ("done": nothing more today - what both refusals say; any other stop is passed on)
                if self.stop_event.is_set() or getattr(e, "chain_end", "") != "done":
                    raise
                self._chores_then_refuse(bot, e)
            teamlead.at_start(bot)         # out of another's team, into ours (the Team tab)
            self._prepare(bot, script)
            self._farming_talents(bot, script)
            self._farming_medals(bot)
        self._chores_first(bot, script)

    def _chores_first(self, bot: Bot, script: Runner) -> None:
        """Character settings: the day's chores not done yet, before the plan or script begins."""
        cfg = chores.config(bot.p)
        name = self.profile or self.character
        if not cfg.get("before_farming") or not chores.due(name, cfg):
            return
        if not chores.due(name, cfg, start=True):
            bot.log(_("the day's unfinished chores have had their tries for today: left until the next game day"))
            return
        bot.log(_("the day's chores first"), speak=True)
        self._keep_before_script(script)
        self._do_the_chores(bot)

    def _do_the_chores(self, bot: Bot, refused: bool = False, drop_kept: bool = False) -> None:
        """The day's chores as at a run's start. After a death they go on (what is done isn't done
        again); after CHORE_DEATHS the run goes on without them. refused: the run won't farm, and
        drop_kept: for the drop time the player keeps."""
        options = {"refused": refused, **({"drop_kept": True} if drop_kept else {})}
        bot.starting_up = True
        try:
            for attempt in range(1, CHORE_DEATHS + 1):
                try:
                    activities.run(bot, "chores", options=options)
                    return                      # (run waits for a restart due within minutes)
                except Respawned:
                    if attempt < CHORE_DEATHS:
                        bot.log(_("died during the day's chores - going on with them"), speak=True)
            bot.log(_("died every time during the day's chores - leaving them for now"), speak=True)
        finally:
            bot.starting_up = False

    def _fresh_plan(self) -> bool:
        """A plan or script being started, not one carried on after its game was lost."""
        return getattr(self, "kind", "") in ("plan", "script") and self.resume_row is None and not self.walk

    def _chores_despite_refusal(self) -> bool:
        """Asked before the game is joined, for a start after the day's stop time: has this run chores
        of the day to do all the same? If not, it is refused at once."""
        if not self._fresh_plan() or not self.profile:
            return False
        try:
            p = settings.load_profile(self.profile)
            cfg = chores.without_practice(chores.config(p))
            return chores_at_start(p) and bool(chores.due(self.profile, cfg, start=True))
        except (OSError, ValueError, TypeError) as e:       # (a profile that can't be read)
            self.log(str(e))
            return False

    def _chores_then_refuse(self, bot: Bot, refusal: Stopped) -> NoReturn:
        """A plan or script refused at its start (the day's stop time, the drop time, the next level):
        the day's chores are done all the same, without practising in the secret room, and nothing
        else - no Before farming list, no script, no end of farming. Refused for the drop time the
        player keeps: they don't go into the secret room at all, a share spends it too."""
        drop_kept = getattr(refusal, "drop_kept", False)
        cfg = chores.without_practice(chores.config(bot.p))
        if drop_kept:
            cfg = chores.without_room(cfg)
        if (self._fresh_plan() and chores_at_start(bot.p)
                and chores.due(self.profile or self.character, cfg, start=True)):
            # the plan's own keep_level too: the secret room's assistant gives experience (a start
            # refused for the stop time hasn't read the plan yet)
            try:
                self._plan_keeps(bot, parse(self.text)[0])
            except (ScriptError, ValueError) as e:      # (what it keeps can't be told: refused at once)
                self.log(str(e))
                raise refusal from None
            bot.log(_("doing the day's chores all the same, then this run stops: {why}", why=refusal), speak=True)
            bot.team_at_end = False          # (a run refused hands no team over)
            self._settle_place()             # nor leaves a place to carry on from, whatever happens now
            try:
                self._do_the_chores(bot, refused=True, drop_kept=drop_kept)
            except DayOver:
                pass                         # (refused already; the chores said why they stopped)
            self._stay_after_refusal(bot)
        raise refusal

    def _stay_after_refusal(self, bot: Bot) -> None:
        """After the chores of a refused start the character stays where they left it, unless their
        walk led onto a map where monsters spawn, which it leaves (as at the end of a Check only)."""
        bot.end_place = ("check",)
        for _try in range(3):
            try:
                bot.finish()
                return
            except Respawned:
                continue                    # died or pulled back on the way: go on from there
            except Stopped as e:
                if self.stop_event.is_set() or getattr(e, "final", False) or getattr(e, "stuck_in_zone", False):
                    raise
                bot.log(str(e))
                return

    def _out_of_danger_at_start(self, bot: Bot) -> None:
        """A run that starts inside a danger zone, or on a map poisoned all over, walks out of it first.
        Not a keyboard tool's: the character stays where the player put it."""
        bot.keyboard_tool = self._keyboard_errand()
        if bot.keyboard_tool:
            return
        poisonmap.survey_start(bot)   # (`survey here` begun on the poison: noted before the walk out)
        hazards.require_out_at_start(bot)
        poisonmap.out_at_start(bot, walk=self.walk)

    def _stopped(self, e: Stopped) -> str:
        """The run stopped itself (stuck, a stop rule, the drop time...): a frozen game says so;
        otherwise guard, and end somewhere safe unless asked to stay."""
        reason = str(e)
        if getattr(e, "told", False):
            self.told_why = reason        # said aloud when it was decided: the end writes it down, and says no more
        if isinstance(e, GameLost):
            self.failed = self.game_lost = True     # nothing to guard: our character isn't in the game
            self.lost_connection, self.login_refused = e.connection, e.refused
            return reason
        bot = self.bot
        if bot is not None:
            hazards.stopped(bot)          # (the player's Stop inside a danger zone: where we are is said)
        if bot is not None and not self.stop_event.is_set() and not self.walk:
            try:
                bot.check_game(force=True)   # a frozen game looks like a stuck walk, or any other failure
                broken = False
            except GameBroken as why:
                reason, broken = str(why), True
                self.failed = self.game_lost = self.symptom = True      # opened again (the window's revive)
            except Exception:      # the game gone: guard finds that out itself
                broken = False
            if not broken and self._server_was_dead(bot, e):
                return reason
            if not broken:
                if getattr(e, "asked", False):
                    smith.not_at_the_end(bot)      # a player called: no detour to a blacksmith on the way
                self.guard(bot, finish=not getattr(e, "stay", False))
                hazards.stopped(bot)          # (a Stop pressed while guarding in a zone)
                self._left_in_zone(bot)
                # called away by a player (come, follow, home): not the end of farming, so no
                # closing the game or the PC; nor a game lost (or another character) meanwhile
                self.ended_by_itself = (not self.stop_event.is_set() and not getattr(e, "stay", False)
                                        and not getattr(e, "asked", False)
                                        and not self.game_lost and not self.other_character
                                        and not getattr(bot, "held_inside", False) and self.end_kind != "stuck")
        return self.why if self.end_kind == "stuck" and self.why else reason

    def _server_was_dead(self, bot: Bot, e: Stopped) -> bool:
        """Did the run stop because the server is dead (no NPC answers, no door opens)? It gives up on
        those sooner than a dead server is known by itself. Found out here, the server is waited for and
        the run counts as lost with its game's connection: it is carried on where it was, rather than
        ended as if the farming were done."""
        if getattr(e, "stay", False) or getattr(e, "asked", False):
            return False                # called away by a player
        try:
            if not deadserver.settle(bot):
                return False
            self.lost_connection = True
        except GameLost as lost:
            self.lost_connection, self.login_refused = lost.connection, lost.refused
            self.log(str(lost), speak=not self.closed_by_force)
        except Stopped:                 # stopped by the player, or another character is in: guard sees to it
            return False
        self.failed = self.game_lost = self.symptom = True
        return True

    def _team_at_end(self, script: Runner) -> bool:
        """Does this run end with the Team tab's end gestures? (TEAM_AT_END_TOOLS above.)"""
        if self.walk or self._checks_only():     # a check changes nothing, so it hands nothing over
            return False
        kind = getattr(self, "kind", "")
        if kind == "tool":
            return self.text.strip() in TEAM_AT_END_TOOLS
        return kind not in ("errand", "trigger") and triggers.farms(script.main, script.subs)

    @staticmethod
    def _plan_keeps(bot: Bot, main: list[Any]) -> None:
        """The plan's own keep_level and keep_drop (its script's top-level lines), in force before
        the lines run."""
        for node in main:
            if getattr(node, "kind", "") == "keep_level":
                bot.level_keep = node.opts["xp"]
            if getattr(node, "kind", "") == "keep_drop":
                bot.drop_keep = node.opts["minutes"]

    @staticmethod
    def _level_first(bot: Bot, main: list[Any], public: bool = True) -> None:
        """Before anything else in a run that farms: the plan's own keep_level (its script's
        top-level line, which only runs after the Before farming list), then "Stop before the
        next level" checked from where we stand - a run that would stop on its first sheet at
        the farm doesn't set out. The drop time left only for a run that farms public maps
        (public): a dungeon spends none."""
        Run._plan_keeps(bot, main)
        bot.level_before_start()
        if not public:
            return
        if dungeonday.on(bot):
            dungeonday.over(bot)         # with dungeons to do it starts all the same, and says so now
        else:
            bot.drop_before_start()      # nor with the day's drop time already used up

    def _prepare(self, bot: Bot, script: Runner) -> None:
        """The Before farming list, unless it is written into the script (`triggers off`), was done by
        the interrupted run this one carries on, or is left out on the farm (_on_the_farm). A list the
        interrupted run was in the middle of is finished wherever the character is by now. Left out,
        it is settled for the run: not done later, in the middle of it, by a run carried on in turn."""
        if self.before_farming_done or self._carried_on_past_before():
            return
        begun = bool((self.resume_row or {}).get("before_places"))
        try:
            empty = not any(row["enabled"] for row in triggers.steps(bot.p, "before"))
        except triggers.TriggerFailed:
            empty = False           # a list that can't be read stops a run that needs it, not one that skips it
        if begun or empty or not self._on_the_farm(bot, script):      # (empty: there is no skip to speak of)
            self._before_farming()
        self.before_farming_done = True

    @staticmethod
    def _on_the_farm(bot: Bot, script: Runner) -> bool:
        """With "Skip this list when the run starts on its first farming map, or next to it" ticked:
        the run starts on the map it farms first (a Stop and a start again where it was farming), or
        one door away from it, among monsters (on its way there), so the Before farming list - often
        a trip to town and back - is left out. True (and said) then. In a town the list runs, beside
        the farm or on the farm's own map: the shops are there."""
        if not bot.p.get("skip_before_on_farm", True) or getattr(bot, "public_off", ""):
            return False                 # (public farming over: the list's dungeons are still to do)
        def done(node: Any) -> bool:
            # a spot whose share of the drop time is used up is skipped by the run without a trip:
            # it isn't the map the run farms first (the Before list ran, or was skipped, by it)
            until = (getattr(node, "opts", {}) or {}).get("until")
            try:
                return until is not None and bool(script.value(until, node.line))
            except Exception:           # not known yet: the line counts, as before
                return False
        first = triggers.first_farm_map(script.main, script.subs, done)
        here = bot.map_id()
        if first is None:
            return False
        there = first in (triggers.HERE, here)
        if not there and (atlas.kind(here) != "field" or not atlas.leads_to(here, first)):
            return False
        me = bot.me()
        if atlas.in_town(here, float(me.get("x", 0)), float(me.get("y", 0))):      # (the cities are on field maps)
            return False
        bot.log(_("already on {map}, where this run farms first - the Before farming list is skipped",
                  map=atlas.label(here)) if there else
                _("right next to {map}, where this run farms first - the Before farming list is skipped",
                  map=atlas.label(first)))
        return True

    @staticmethod
    def _farming_talents(bot: Bot, script: Runner) -> None:
        """Character settings, Talents: the talents for farming on before the run sets out - a trip to
        the nearest talent master, there and back to the first farming map, even from that map (a run
        that farmed with the wrong ones until its next town trip had them wrong all night)."""
        p: dict[str, Any] = getattr(bot, "p", None) or {}
        if not p.get("farm_talents", False):
            return
        first = triggers.first_farm_map(script.main, script.subs)
        here = bot.map_id()
        # (no way back to a farm that public farming being over leaves out)
        farm = here if first in (None, triggers.HERE) or getattr(bot, "public_off", "") else first
        try:
            talents.for_farming(bot, back_to=(farm, None) if farm != here else None)
        except Respawned:
            # died on the way to the talent master: the run goes on from where it came back (its
            # trip to the farm starts there), with the talents as they are
            bot.log(_("died on the way to the talent master - farming with the talents as they are"), speak=True)

    @staticmethod
    def _farming_medals(bot: Bot) -> None:
        """Character settings, Medals: the medals for farming worn before the run sets out, wherever
        it starts (no NPC, no cost). First the bonus of medals that share a name is read, once each,
        for the settings window. Medals as they were are no reason not to farm (for_farming says what
        it couldn't change); a stop - Stop, the day's stop while a medal cools down - is passed on."""
        try:
            medals.learn_bonuses(bot)
            p: dict[str, Any] = getattr(bot, "p", None) or {}
            if p.get("farm_medals", False):
                medals.for_farming(bot)
        except (ValueError, TypeError, KeyError) as e:      # a saved list edited by hand
            bot.log(_("the medals for farming weren't put on: {err}", err=e))

    def _medals_back(self) -> None:
        """Character settings, Medals: the usual medals worn again when farming ended by itself,
        wherever it ended, after the After farming list. Once a run, best effort as _talents_back."""
        bot = self.bot
        p: dict[str, Any] = getattr(bot, "p", None) or {}
        if (getattr(self, "medals_back_done", False) or bot is None or self.walk or not self.ended_by_itself
                or not self._farming_ended() or self.stop_event.is_set() or not p.get("farm_medals", False)
                or not p.get("medals_back", False) or getattr(self, "other_character", False)
                or self._dead(bot)):
            return
        self.medals_back_done = True
        try:
            medals.put_back(bot)
        except Stopped as e:
            stuck = getattr(e, "stuck_in_zone", False)
            if stuck:
                self._stuck_after(e)
            elif getattr(e, "final", False) and not (getattr(e, "asked", False) or getattr(e, "stay", False)
                                                      or getattr(e, "gear_broken", False)):
                raise       # (gear: the run is at its end already - only said)
            self.log(_("the usual medals weren't put back: {err}", err=e))
            if stuck:
                self._watch_handed_over(bot)
        except Exception as e:
            carry_on(e, "putting the usual medals back")
            self.log(_("the usual medals weren't put back: {err}", err=e))

    def _talents_back(self) -> None:
        """Character settings, Talents: the usual talents back on when farming ended by itself in a
        town with a talent master (talents.put_back), after the After farming list. Once a run."""
        bot = self.bot
        p: dict[str, Any] = getattr(bot, "p", None) or {}
        if (getattr(self, "talents_back_done", False) or bot is None or self.walk or not self.ended_by_itself
                or not self._farming_ended() or self.stop_event.is_set() or not p.get("farm_talents", False)
                or not p.get("talents_back", False) or self._dead(bot)):
            return
        self.talents_back_done = True
        # Best effort: talents left as they were are no reason to lose the end of farming (the
        # after-stop action, the run counted as ended by itself). Only a game gone, or another
        # character in it, is passed on: the end handles those as it always does.
        try:
            talents.put_back(bot)
        except WrongCharacter:
            self.other_character, self.end_kind = True, "player"     # (before the finally: hands off)
            raise
        except Stopped as e:
            stuck = getattr(e, "stuck_in_zone", False)
            if stuck:
                self._stuck_after(e)
            elif getattr(e, "final", False) and not (getattr(e, "asked", False) or getattr(e, "stay", False)
                                                      or getattr(e, "gear_broken", False)):
                raise       # (gear: the run is at its end already - only said)
            self.log(_("the usual talents weren't put back: {err}", err=e))
            if stuck:
                self._watch_handed_over(bot)
        except Respawned:
            self.log(_("the usual talents weren't put back: died on the way"))
        except Exception as e:
            carry_on(e, "putting the usual talents back")
            self.log(_("the usual talents weren't put back: {err}", err=e))
        finally:
            self._off_again(bot)

    def _before_farming(self) -> None:
        """Run the saved preparation sequence once. An ordinary unchecked failure is logged;
        a failed deterministic action, Stop or a lost/frozen game prevents farming."""
        bot = self.bot
        if self.before_farming_done or bot is None:
            return
        self.before_farming_done = True
        self.before_places.update((self.resume_row or {}).get("before_places") or {})
        bot.starting_up = True           # (a chores step of the list counts its tries, as the box's)
        try:
            triggers.run_stage(bot, "before", self.log, self.stop_event.is_set, self.farming_window)
        finally:
            bot.starting_up = False

    def farming_window(self) -> None:
        """Before a trigger step that farms: Stopped when the day's farming is over (the daily
        stop has passed and the drop time hasn't reset yet), else the daily stop armed for the
        step - again after a stop that already fired, since a new game day may have begun."""
        bot = self.bot
        if bot is None:
            return
        bot.day_gate()                  # one passed over on the way here still counts
        if dungeonday.on(bot):
            dungeonday.over(bot)        # its lines hold themselves to the day (dungeonday.armed)
            return
        day_end, blocked = daily.plan(settings.load_app())
        if blocked:
            over = Stopped(_("the day's farming is over - the drop time resets at {reset}; start again "
                             "after that", reset=blocked))
            over.normal_end = True      # the daily stop: nothing went wrong
            raise over
        if day_end:
            bot.daily_stop_at = day_end.timestamp()
            bot.daily_reset = daily.reset_clock()
            bot.daily_done = False

    def _after_farming(self) -> None:
        """The Character settings' after-farming triggers (engine/triggers.py: Sell shards now,
        Clean the bag now, Update shard prices, Gathering, Store items now), each one ticked, one
        after the other, the same as from the Tools menu. Only after a farming run that ended by
        itself - the plan done, a stop rule, the daily stop - as the after-stop action is: never
        after Stop, a lost or frozen game, `come`/`follow`, a tool or the walking assistant. Before
        the results close (each job's earnings are its own, apart from farming) and before the game
        is closed or the PC shut down. Once a run. Failed deterministic actions stop the remaining
        sequence; ordinary unchecked failures are logged and continue. Stop ends them all."""
        bot = self.bot
        if (self.after_farming_done or bot is None or self.walk or not self.ended_by_itself
                or not self._farming_ended()
                or getattr(self, "kind", "") in ("tool", "trigger")):
            return
        self.after_farming_done = True
        if self._dead(bot):
            # a respawn menu that never opened ended the run: no errand walks off with a dead
            # character (seen: the shard sale set off while the player respawned by hand)
            self.log(_("still dead - the after-farming list is left out"), speak=True)
            return
        # the farming is over, so the daily stop cuts no step short; a step that farms is held to
        # the day's window all the same (farming_window arms it again)
        try:
            self.stage = "after"
            self.save_place()           # a game lost from now on is carried on in this list, not in the script
            stats.after_list(bot)       # what its jobs sell or store of the farm's shards counts for the farm too
            triggers.run_stage(bot, "after", self.log, self.stop_event.is_set, self.farming_window,
                               skip=self.after_done, progress=self._after_step_over)
        except (GameLost, GameBroken, WrongCharacter, AgentError) as e:
            self._lost_at_end(e)
        except Stopped as e:
            if not getattr(e, "stuck_in_zone", False):
                raise
            self._stuck_after(e)
            self._watch_handed_over(bot)     # left in a zone: potions and heals where it is, as after guard()
        else:
            if self.stop_event.is_set():
                # Stop pressed on the list (or Uncle Farmer closing on it, carried on there): the run
                # didn't end by itself, so nothing is closed and no shutdown is armed again
                self.ended_by_itself = False
        finally:
            self._farming_over(bot)
            self._left_in_zone(bot)     # (a farm of the list stopped in a zone or a poisoned map)
            self._off_again(bot)

    def _after_step_over(self, job: str) -> None:
        """An After farming step is over: kept with the run's place, for a cut that comes later."""
        self.after_done.append(job)
        self.save_place()

    def _stuck_after(self, e: Exception) -> None:
        """The character couldn't get out of a danger zone once farming was over: it is the player's
        now - nothing closed or shut down, and a character chain stops with the reason."""
        self.ended_by_itself = False
        self.why, self.end_kind = str(e), "stuck"
        if getattr(e, "told", False):
            self.told_why = self.why      # said at the hand-over: the end writes it down only

    def _lost_at_end(self, e: Exception) -> None:
        """The game went (or another character came in) once farming was over - on the walk out of a
        danger zone, while watching a character left there, or during the After farming list: a run
        that did not end by itself, so nothing is closed (a lost game keeps the run's place, and the
        window opens it again)."""
        self.ended_by_itself = False
        if isinstance(e, (GameLost, WrongCharacter)):
            self._lost_while_guarding(e)
        else:
            self.failed = self.game_lost = True       # frozen, or the connection gone
            self.link_silent = _silent_link(e)
            self.log(str(e) if isinstance(e, GameBroken) else _("lost the connection to the game") if str(e) != "no_game"
                     else _("the game isn't running with the agent"), speak=not self.closed_by_force)

    @staticmethod
    def _farming_over(bot: Bot) -> None:
        """The run is ending: the daily stop, there to stop the farming, has nothing left to stop."""
        bot.daily_done = True
        bot.day_pending = False

    def _off_again(self, bot: Bot) -> None:
        """The run's end got off the beast (and put the pet away when asked) before the list, and
        the list's trips get back on to travel: off again once it is over, so the run still ends
        on foot (seen: both characters left riding in town after a shard sale). Not after Stop."""
        if self.stop_event.is_set() or self.end_kind == "stuck" or self.other_character:
            return      # (stuck in a danger zone: its beast stays on; another character: not ours to touch)
        from . import beasts, pets
        try:
            beasts.off(bot)
            if bot.p.get("pet_recall_at_end", False):
                pets.recall(bot)
        except Stopped:
            pass                       # the game went away meanwhile: nothing to get off
        except Exception as e:         # a beast left on is no reason to lose the run's end
            carry_on(e, "getting off the beast after the after-farming list")

    @staticmethod
    def _dead(bot: Bot) -> bool:
        try:
            return bot.me().get("hp", 1) <= 0
        except Exception:             # the game can't be read: the errands find that out themselves
            return False

    def _crashed(self, e: Exception) -> str:
        carry_on(e, "the run")
        reason = _("unexpected error: {err}", err=repr(e))
        _write_crash(self.title, self.character, self.log_path)
        if self.bot is not None and not self.stop_event.is_set() and not self.walk:
            self.log(reason, speak=True)
            self.guard(self.bot)      # a bug is no reason to stand still while monsters hit us
        return reason

    # ---------------------------------------------------------------- restart_game
    def allow_restart(self, most: int) -> str:
        """restart_game: "" and counted (today's restarts of this character, at most `most`) when this run
        may end for its game to be closed and opened again; else why not."""
        if not self.keeps_place():
            return _("only a plan or a script can")
        if self.in_chain or self.in_transfer:
            return _("not in a character chain or an arnebia transfer")
        if not settings.load_app().get("restart_lost_games", True):
            return _("opening a game again is unticked in File, Settings")
        key = self.profile
        if not key or not any(settings.same_character(known, key)
                              for known, _email in settings.automatic_login_profiles()):
            return _("the bot can't log in to this character by itself: log in to it once by hand")
        try:
            count = resume.take_script_restart(key, most)
        except OSError as e:
            return _("today's restarts couldn't be counted: {err}", err=e)
        if count is None:
            return _("the limit of {n} for today is reached", n=most)
        self.restart_count = (count, most)
        return ""

    def _restart_place(self) -> dict[str, Any]:
        """The place restart_game leaves: the script from its first line, with what the run keeps (where
        it started, its bag, the Before farming list done, its results) and the schedule that started it."""
        row = self._row_of({"path": [], "vars": {}, "minutes": 0.0, "kills": 0}, False)
        row["restart"] = True
        if self.schedule is not None:
            row["schedule"] = list(self.schedule)
        return row

    # ---------------------------------------------------------------- the run's place
    def chain_gathering(self) -> bool:
        return getattr(self, "in_chain", False) and (getattr(self, "kind", ""), self.title) == chain.GATHERING

    def keeps_place(self) -> bool:
        """Only a plan or a script is carried on: a tool, a trigger list, an errand or the walking
        assistant is quick to start again by hand."""
        return getattr(self, "kind", "") in ("plan", "script") and not self.walk

    def _take_place(self, script: Runner) -> None:
        """Carrying on an interrupted run (the window set resume_row): its place, when it is the
        same plan or script as then; an edited one starts from its beginning."""
        if not self.keeps_place():
            if self.chain_gathering() and self.resume_row is not None:
                self._take_bag(self.resume_row)     # no place to go back to, but it is the same run
            return
        self.script = script
        script.on_place = self.save_place      # once its own lines are over, each line of on_stop is kept as it begins
        row = self.resume_row
        if row is None:
            # a fresh start takes the character's place over: one kept from before (a run given up with its
            # account in use) must not be taken up should this one be lost before its first save
            resume.clear(self.profile)
            return
        if row.get("text") != resume.fingerprint(self.text):
            self.resume_row = None
            resume.clear(self.profile)
            self.log(_("{what} changed since it was interrupted, so it starts from the beginning", what=self.title))
            return
        self._take_start(row)
        self._take_bag(row)
        self._take_potions(row)
        self._take_public_off(row)
        if self._carrying_on_after_list():
            self.carried_in_after, self.stage = True, "after"
            saved: Any = row.get("after_done")
            self.after_done = [str(job) for job in cast("list[Any]", saved) if isinstance(job, str)] \
                if isinstance(saved, list) else []
        else:
            script.resume_from(row)
            self.carried_in_on_stop = bool(getattr(script, "carrying_ending", False))
            if not self.carried_in_on_stop:
                self.body_row = dict(row)         # (what a Stop taken for a lost game goes back to: _body_place_back)
        if self.tally is not None and isinstance(row.get("chain"), str):
            self.tally.chain = row["chain"]      # the results add the parts up at the end
        if self.carried_in_on_stop:
            self.log(_("carrying on the end of {what}: only the steps after farming are left", what=self.title),
                     speak=True)
        elif row.get("restart"):
            self.log(_("{what} starts again from its first line, its game restarted", what=self.title), speak=True)
        else:
            self.log(_("carrying on the interrupted run of {what}", what=self.title), speak=True)

    def _carrying_on_after_list(self) -> bool:
        """The row this run is carried on from was saved inside the After farming list (and is of this
        very plan or script)."""
        row = self.resume_row
        return (row is not None and row.get("stage") == "after" and self.keeps_place()
                and row.get("text") == resume.fingerprint(self.text))

    def _carrying_on_on_stop(self) -> bool:
        """The row this run is carried on from was saved once the script's own lines were over - in on_stop
        or on the way to the end place after it (resume.ON_STOP) - and is of this very plan or script.
        The After list comes first: a row saved in it says so ("stage") whatever else it holds."""
        row = self.resume_row
        return (row is not None and row.get("stage") != "after" and resume.on_stop_cause(row) is not None
                and self.keeps_place() and row.get("text") == resume.fingerprint(self.text))

    def _carry_on_stop_state(self, bot: Bot, script: Runner) -> None:
        """What the end of a run reads of the part before it, set without doing anything of it: the run had
        farmed (or not: the after-stop action and the After list are for a run that did), its Before list is
        done, the Team tab's end is due. The Before farming list, the talents, the medals, the chores and
        the team come before farming, which is over: none of them comes again."""
        cause: dict[str, Any] = getattr(script, "ending", None) or {}
        self.before_farming_done = True
        places: Any = (self.resume_row or {}).get("before_places")
        if isinstance(places, dict):
            self.before_places.update(cast("dict[str, Any]", places))     # (kept in the next row too)
        bot.farmed = cause.get("farmed") is True
        if triggers.farms(script.main, script.subs):
            bot.team_at_end = True

    def _take_start(self, row: dict[str, Any]) -> None:
        """Where the first part of this run started - "back to start" and `home` mean that place, not
        wherever the game was opened again. A row that doesn't say, or says it badly, changes nothing."""
        start: Any = row.get("start")
        bot = self.bot
        if bot is None or not isinstance(start, list):
            return
        where = cast("list[Any]", start)
        if len(where) < 3 or not all(type(n) is int for n in where[:3]):
            return
        bot.start_place = (where[0], where[1], where[2])
        name = where[3] if len(where) > 3 else None
        bot.start_name = name if isinstance(name, str) else None

    def _take_public_off(self, row: dict[str, Any]) -> None:
        """A run with dungeons whose public farming was over: it stays over for the run carried on, also when
        what is left of it has no dungeon any more (it must not farm past the time the player keeps). Nor does
        one that started on an earlier game day farm on the new one: the reset passed during its dungeons."""
        off: Any = row.get("public_off")
        began: Any = row.get("public_day")
        bot = self.bot
        if bot is None:
            return
        if not isinstance(began, str):
            began = ""
        if off not in (dungeonday.DAY, dungeonday.DROP):
            off = dungeonday.DAY if began and began != daily.game_day() else ""
        if (off or began) and not dungeonday.on(bot):
            self._start_with_dungeons(bot, False)
        if began:
            self.public_day = began
        if off:
            bot.public_off = off
            dungeonday.say(bot)

    def _take_potions(self, row: dict[str, Any]) -> None:
        """A run cut while it practised in the secret room for want of potions: the empty bag still
        stops it at its farm, rather than be taken for a bag that never had any. A row without it,
        or a damaged one, changes nothing."""
        out: Any = row.get("potions_out")
        if self.bot is not None and isinstance(out, list):
            self.bot.had_potions([k for k in cast("list[Any]", out) if isinstance(k, str)])

    def _take_bag(self, row: dict[str, Any]) -> None:
        """The bag the first part of this run began with (only_this_run: what was ours, not the run's):
        a run carried on is the same run, so what its first part picked up is still its own - taken up
        again from the bag now, all of it would be "before the run" and never sold or stored. A row
        that has none (an older version's), a damaged one, or one saved by an agent that numbered the
        items differently changes nothing: the run reads its start itself, at its first farm."""
        bot = self.bot
        start = resume.bag_from_row(row.get("bag_start"))
        if bot is None or start is None or getattr(bot, "bag_start", None) is not None:
            return
        if town.start_fits(bot, start):
            bot.bag_start = start

    def _carried_on_past_before(self) -> bool:
        """The interrupted run had done its Before farming list: not again."""
        row = self.resume_row
        if row is not None and row.get("before_done"):
            self.before_farming_done = True
            return True
        return False

    def _keep_place(self) -> None:
        """Save the run's place now and then, on a thread of its own, until the run ends."""
        if self.script is None:
            return

        def work() -> None:
            while not self.stop_event.wait(resume.SAVE_EVERY) and not self.place_done:
                self.save_place()
        threading.Thread(target=work, daemon=True, name="unclefarmer-place-%d" % self.pid).start()

    def save_place(self) -> None:
        script, key = self.script, self.profile
        if script is None or not key:
            return
        try:
            phase = script.phase()      # (this may be the thread that keeps the place now and then: see below)
            where: dict[str, Any] | None = script.position()
            after = self.stage == "after"
            if after:
                where = {"path": [], "vars": {}, "minutes": 0.0, "kills": 0}   # the script is over: only its list is left
            if where is None:
                return
            row = self._row_of(where, after)
            with self.place_lock:
                # A place read as the script's own lines ended (or on_stop did) is older than the one the
                # script's thread keeps itself at that moment: writing it would put the run back where it was.
                if not self.place_done and script.phase() == phase:
                    if not after and resume.ON_STOP not in row:
                        self.body_row = dict(row, day=daily.game_day())      # (see _body_place_back)
                    resume.save(key, row)
        except Exception as e:      # a place that can't be kept must never stop the run
            carry_on(e, "keeping the run's place")

    def _row_of(self, where: dict[str, Any], after: bool) -> dict[str, Any]:
        """The row the run's place is saved as: where the script is, and what the run keeps with it."""
        row = dict(where, item="%s:%s" % (getattr(self, "kind", ""), self.title), title=self.title,
                   text=resume.fingerprint(self.text), before_done=self.before_farming_done,
                   saved=time.time())
        place: Where | None = getattr(self.bot, "start_place", None)
        if place:                  # the whole run's start, kept through every part carried on
            row["start"] = [int(place[0]), int(place[1]), int(place[2]), getattr(self.bot, "start_name", None)]
        without: list[str] = getattr(self.bot, "practising_without", [])
        if without:                # out of potions, practising: a run carried on stops for them again
            row["potions_out"] = list(without)
        row.update(self.day_marks())
        bag = resume.bag_row(self.bot)
        if bag is not None:        # the bag the run began with: what was already in it is not the run's
            row["bag_start"] = bag
        if after:
            row["stage"] = "after"
            row["after_done"] = list(self.after_done)
        if self.before_places:     # what the Before farming list's steps fixed (XP loser: what is lost)
            row["before_places"] = copy.deepcopy(self.before_places)
        tally = self.tally
        if tally is not None:      # the first part's start names the whole run's parts
            row["chain"] = tally.chain or stats.start_stamp(tally.started)
        return row

    def day_marks(self) -> dict[str, str]:
        """What the run's place keeps of the day for a run with dungeons (engine/dungeonday.py): the game day
        it started on, and that its public farming is over. {} for any other run."""
        marks: dict[str, str] = {}
        off: str = getattr(self.bot, "public_off", "")
        if off:
            marks["public_off"] = off
        day: str = getattr(self, "public_day", "")
        if day and dungeonday.on(self.bot):
            marks["public_day"] = day
        return marks

    def _keep_before_script(self, script: Runner) -> None:
        """The run's place saved before the day's chores: the Before farming list is over (or was
        skipped), and a game lost during them must not bring it back. A run carried on keeps the
        place it carries on from."""
        key = self.profile
        if script is not self.script or not key:     # (only a plan or a script keeps its place)
            return
        self.before_farming_done = True
        try:
            where: dict[str, Any] = {"path": [], "vars": {}, "minutes": 0.0, "kills": 0}
            row = self._row_of(dict(self.resume_row or where), False)
            with self.place_lock:
                if not self.place_done:
                    resume.save(key, row)
        except Exception as e:
            carry_on(e, "keeping the run's place")

    def _settle_place(self) -> None:
        """The run is over: its place kept when it didn't end (the game lost, Uncle Farmer closing),
        else taken away - a finished run, Stop, or a failure that carrying on would only repeat."""
        with self.place_lock:
            if self.place_done:
                return
            self.place_done = True
        if self.script is None:
            return
        if self.restart_asked and self.profile and not self.stop_event.is_set():
            # kept too should Uncle Farmer close meanwhile: its next start offers to start it again
            try:
                self.restart_row = self._restart_place()
                resume.save(self.profile, self.restart_row)
            except Exception as e:
                carry_on(e, "keeping the place restart_game starts from")
            return
        keep = ((self.game_lost or self.app_closing) and not self.ended_by_itself
                and self.login_refused not in takeback.BANNED)
        try:
            if keep:
                self._body_place_back()
                self.log(_("the run's place is kept: it can carry on from there"))
            else:
                resume.clear(self.profile)
        except Exception as e:
            carry_on(e, "settling the run's place")

    def _body_place_back(self) -> None:
        """The script's own lines ended on a Stop of trouble (not a rule, the day's stop or a call), and the end
        took that Stop for a symptom of a lost game (the server was dead, the game frozen, the game gone as
        the run guarded its way out): the run carries on in its lines, where it was, as it did before on_stop
        kept a place of its own - not in the on_stop that followed the Stop, which would go on to end the
        run for good, with no more farming. A game found lost at the very first check of on_stop (GameLost, a
        lost connection) is the same symptom: nothing of on_stop had run to lose it, so it was gone as the
        script stopped. The place on_stop kept stays when the game was lost for itself, later in on_stop, when
        the lines ended by themselves or on purpose, in After list rows, and in a run that is only carrying
        on the end of another (it has no lines of its own: the row it began from is the place)."""
        script = self.script
        cause: Any = getattr(script, "ending", None)
        if (not (self.symptom or self._lost_as_on_stop_began(script)) or self.stage == "after"
                or not isinstance(cause, dict) or not self.profile
                or cast("dict[str, Any]", cause).get("why") != "stopped"
                or cast("dict[str, Any]", cause).get(resume.ON_PURPOSE) or getattr(script, "carrying_ending", False)):
            return
        if self.body_row is not None:
            bag = resume.bag_row(self.bot)
            if bag is not None:     # the bag the run began with, as known now (a row saved before its first farm has none)
                self.body_row["bag_start"] = bag
            resume.save(self.profile, self.body_row)
        else:
            resume.clear(self.profile)            # no place was kept yet: the run begins again, as with none

    def _lost_as_on_stop_began(self, script: Any) -> bool:
        """The game was found lost at the very first check of the script's on_stop block (it has lines, and the
        first of them never got past that check): it was already gone as the script stopped."""
        return bool(self.game_lost and getattr(script, "on_stop", None) and not getattr(script, "ending_begun", True))

    # ---------------------------------------------------------------- the end
    def _end(self, app: dict[str, Any], reason: str) -> None:
        """However it ended: the results finished, the game let go, said, saved and reported - and
        then, whatever of that failed, on_done() once, which takes the run off the window's list.
        Results that couldn't be saved (a full disk) once left the window saying "Already running"
        with Start greyed out until the app was restarted. What failed is logged after on_done and
        passed to carry_on (in tests: raised), the first failure first, never one hiding another."""
        failures: list[tuple[str, Exception]] = []
        self._settle_place()
        try:
            self._wrap_up(app, reason, failures)
        except Exception as e:      # nothing on the way out may keep the run on the list
            failures.append(("ending the run", e))
        finally:
            self._done(reason, failures)

    def _done(self, reason: str, failures: list[tuple[str, Exception]]) -> None:
        if self.done_called:
            return
        self.done_called = True
        try:
            self.on_done(reason, self)
        except Exception as e:
            failures.append(("telling the window the run ended", e))
        self.end_failures = list(failures)
        for where, e in failures:
            try:
                self.log(_("couldn't finish the run ({where}): {err}", where=where, err=e))
            except Exception:
                pass                # the log is the window too; the failure still goes to carry_on
        if len(failures) == 1:
            carry_on(failures[0][1], failures[0][0])
        elif failures:
            carry_on(ExceptionGroup("the run's end", [e for _w, e in failures]), "the run's end")

    def _wrap_up(self, app: dict[str, Any], reason: str, failures: list[tuple[str, Exception]]) -> None:
        bot = self.bot
        if bot is not None:
            # the run is over: what is read now is for the results, and never brings the character back
            # (Stop on a paused run put out whoever was playing it meanwhile)
            bot.__dict__["_once"] = "end"
        if self.tally:
            self._last_readings(bot)
            self.tally.why = reason          # kept in the run's record: the Results window says it
            try:
                self.tally.finish(bot)
            except Exception as e:
                carry_on(e, "finishing the results on the way out")
                try:
                    self.tally.finish()
                except Exception as e:
                    carry_on(e, "finishing the results without the bot")
                    self.log(_("couldn't finish the results: {err}", err=e))
        if self.link:
            self._pause_card(bot)
            self._let_go(app, bot, self.link)
        # (a reason the bot said aloud when it stopped on it is written down here, not said a second time;
        # nor is one when the player closed the game by force: the window says that itself)
        self.log(_("stopped: {why}", why=reason),
                 speak=not (self.closed_by_force or (self.told_why and reason == self.told_why)))
        told = bool(self.bot is not None and self.bot.__dict__.get("short_told"))    # (come's answer said it)
        tell = getattr(self, "tell", None)
        if tell and not told and not self.stop_event.is_set() and reason != _("arrived"):
            try:
                tell(_("Stopped: {why}", why=reason))      # e.g. lost sight of them
            except Exception as e:
                carry_on(e, "telling the player the run stopped")
        if self.tally:
            try:
                self.tally.save()
            except Exception as e:  # the results are still reported below, from memory
                failures.append(("saving the results", e))
                self.log(_("couldn't save the results: {err}", err=e), speak=True)
            r, *jobs = self.tally.results()
            if not getattr(self.tally, "chain", None):
                stats.settle_kind(r)                # (a part of a run carried on is the run's, as runs() reads it)
            whole, parts = stats.whole_run(r)       # a run carried on: with its parts before
            title = (_("Results of {what}, its {n} parts added up (it was interrupted and carried on)",
                       what=self.title, n=parts) if parts > 1 else _("Results of {what}", what=self.title))
            for line in stats.report(whole, title).splitlines():
                self.log(line)
            for job in jobs:              # chores or the Gem Maker on the way: apart from farming
                for line in stats.report(job, _("Results of {what}", what=job["run"])).splitlines():
                    self.log(line)
            if app.get("results_speak", "end") == "end":
                self.log(stats.short(whole, self.tally.drop_left), speak=True)

    def _pause_card(self, bot: Bot | None) -> None:
        """A farming run over: its running experience card paused (xp_card_pause), so the minutes
        aren't spent standing in town. Not after Stop: the player is there, and every wait would
        end at once. Never another character's card. Best effort - the game may already be gone."""
        if (bot is None or self.walk or self.stop_event.is_set() or getattr(self, "other_character", False)
                or not getattr(bot, "farmed", False)):
            return
        try:
            same = getattr(bot, "same_character", None)     # (another may have come in since the last look)
            if same is not None:
                same(bot.a.json("mem self"))
            xpcard.away(bot, _("farming is over"))
        except WrongCharacter:
            pass                                            # that character's card is theirs
        except Exception as e:
            carry_on(e, "pausing the experience card at the end")

    def _last_readings(self, bot: Bot | None) -> None:
        """Before the results close: the kills the game reported since the bot last looked, and a
        fresh character sheet. The sheet is read without waiting while farming (agent 43), so the
        last reading can be a few seconds old; the long-run simulator caught each run's results
        coming out a kill and its contribution short. Only the keyless sheet: the key would open
        a window at the end. Best effort - the game may already be gone."""
        if bot is None or not self.link:
            return
        try:
            if hasattr(bot, "count_kills"):
                bot.count_kills()
            if getattr(bot, "agent_sheet", False) and hasattr(bot, "ask_sheet"):
                bot.ask_sheet(force=True)
        except Exception as e:      # a lost game, a stop: the results keep what they had
            carry_on(e, "the last readings for the results")

    def _let_go(self, app: dict[str, Any], bot: Bot | None, link: AgentLink) -> None:
        """The keys let go, the game's speech back, and the after-stop action, then the link closed. (The
        sounds a script muted are not the run's to give back: each script does, as it ends.)"""
        try:
            if bot is not None and hasattr(bot, "let_go"):
                bot.let_go()      # only this run's keys; a `keysup` could drop another controller's
            else:
                link.send("keysup")
            if self.muted and self.speech_mode_now() != "always" and self.speech_choice != "off":
                link.send("speech on")
            # a row of a character chain: the chain's end decides (the next character comes in this game)
            self.after_stop = ("nothing" if getattr(self, "in_chain", False) or getattr(self, "in_transfer", False)
                               else app.get("after_stop", "nothing"))
            if self.ended_by_itself and self.farmed() and self.after_stop in ("close_game", "shutdown"):
                # the game closes as its own close button does; a shutdown waits for every bot
                self.log(_("farming is over - closing the game"), speak=True)
                link.send("arm")
                link.send("closegame")
        except (AgentError, OSError) as e:
            self.log(_("couldn't finish at the game's end: {err}", err=e))
        link.close()
