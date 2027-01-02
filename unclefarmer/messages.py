"""Private messages: polite replies to strangers, and commands and answers for trusted players.

Set them up in Messages, Private messages (Ctrl+Shift+M). Each game answers its own private
messages the moment they arrive, through the game's own private chat, so it works with the game's
speech silenced too. The only wait is the game's own rule of one line every 2 seconds, which
matters only when several answers are due together.

Strangers: while a bot runs (or always, or never - you choose), each gets a few lines from the
reply list at once, never the same line twice, then one goodbye line and silence for a while.
Several messages in a row get one answer, not several, and one person never gets two of these
answers within 20 seconds.

Trusted players (the names or ids you list) can instead send a command as the whole message:
    help [command]  status  where  players  pet  results  today  bag  drop  pause  resume  stop
    start [plan]  home  come [map]  follow  unfollow  buff [off]  respawn crystal|map|city  add
    leader  leave  mute  unmute  next  quit game  wait [minutes]
Send "help" to get this list from the character, or "help follow" (a command's name) to know what
that one does. wait works only once you tick the box that lets them log the character out, in the
same window. One action at a time: while one is under way (a wait, a walk home...), another is
answered "Busy" - the questions (status, where, results...) and stop, pause, resume and quit game
always work. Anything else they write is treated as a chat between people and answered at most
with a short "away" note while a bot runs. Team invites from trusted players are accepted.
"""
# (How it works, for the developer: one Messenger thread per game client, started and stopped by the
# main window. It reads the private messages the agent collects (agent v15 `pms`) and answers through
# the game's own private chat (`pm`). Nothing is checked on a timer: the messenger keeps a request
# open (`pms <after> <ms>`) that the agent answers the instant a private message packet arrives.
# Team invites are accepted in engine/team.py.)

from __future__ import annotations

import collections
import os
import random
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol, TypeVar, TypeVarTuple

from . import applog, chat, jsonio, keepkeys, nearby, paths, settings, stats, trust
from .clock import CLOCK, Clock
from .engine import follow, hazards, logout, poisonmap, team, zonewalk
from .engine.bot import Bot, Stopped
from .engine.botparts.parts import Where
from .errors import carry_on
from .i18n import _
from .link import AgentError, AgentLink, OpenLink, server_name
from collections.abc import Iterable

if TYPE_CHECKING:
    from .engine.runner import Run

MESSAGES_DIR = os.path.join(paths.APP, "messages")
REPLIES_FILE = os.path.join(MESSAGES_DIR, "replies.txt")
GOODBYES_FILE = os.path.join(MESSAGES_DIR, "goodbyes.txt")
AGENT_PMS = 16
GAP = 2.1                    # seconds between two of our lines: the game refuses a second within 2 s
REPLY_GAP = 20.0             # seconds at least between two automatic replies to one stranger
LOOK_EVERY = 2.0             # seconds between looks for trusted players in view (`come` finds them later)
WAIT = 1.0                   # longest a "tell me when a message comes" request is held open
NOT_A_COMMAND = "- "         # before a line of ours that would read as a command (not_orders)

DEFAULTS = {
    "pm_replies": "running",     # answer strangers: "running" (while a bot runs), "always", "never"
    "pm_trusted": [],            # names (any case) or game ids allowed to give commands
    "pm_call_by_name": True,     # a reply line without {name} starts with the player's name
    "pm_commands": True,
    "pm_commands_in_front": True,  # take trusted players' commands while the game's window is in front too
    "pm_max_replies": 4,         # lines to one stranger before the goodbye
    "pm_quiet_minutes": 60,      # after the goodbye, silence for this long
    "pm_delay": [0, 0],          # seconds before answering a stranger (0 = at once)
    "pm_speak": "trusted",       # speak arriving messages: "never", "trusted", "everyone"
    "pm_away_note": True,        # trusted chat while a bot runs: one short note every half hour
    "pm_accept_invites": True,   # accept team invites from trusted players
    "pm_wait": False,            # trusted players may log the character out for a while (wait)
    "pm_wait_minutes": logout.DEFAULT_MINUTES,   # a wait with no number
}

DEFAULT_REPLIES = """Hi {name}! I'm away from the keyboard right now.
Sorry, I can't chat at the moment.
I'm busy right now. Try again later.
Not around at the moment, back later.
"""

DEFAULT_GOODBYES = """I'll be back later. Bye for now.
Talk to you later.
"""

# command word -> (takes words after it, help text)
COMMANDS = collections.OrderedDict([
    ("help", (True, "help [command]: this list, or what one command does")),
    ("status", (False, "what I'm doing")),
    ("where", (False, "map and place")),
    ("players", (False, "who is near me")),
    ("pet", (False, "my pet's HP and MP")),
    ("results", (False, "this run's results")),
    ("today", (False, "today's results")),
    ("bag", (False, "load and potions")),
    ("drop", (False, "drop time left")),
    ("pause", (False, "hold still")),
    ("resume", (False, "go on")),
    ("stop", (False, "end the run somewhere safe")),
    ("start", (True, "start [plan]")),
    ("home", (False, "back to where farming started, then stop")),
    ("come", (True, "come [your map, or the E key's text copied with Shift+C]: walk to you")),
    ("follow", (False, "stay with you and help you fight")),
    ("unfollow", (False, "stop following")),
    ("buff", (True, "buff (or buff off): use buffs while following you")),
    ("respawn", (True, "respawn crystal|map|city: how I come back after a death while following you")),
    ("add", (False, "take your team application")),
    ("leader", (False, "make you team leader")),
    ("leave", (True, "leave (or quit): leave the team")),
    ("mute", (False, "silence the game")),
    ("unmute", (False, "the game talks again")),
    ("next", (False, "the character chain: this character is done, the next one comes")),
    ("quit", (True, "quit game: close the game")),
    ("wait", (True, "wait [minutes]: log out for a while, then back in and go on")),
])
# answered at any time, even while an action is under way: questions, and the ways to stop
FREE = {"help", "status", "where", "players", "pet", "results", "today", "bag", "drop", "pause", "resume", "stop",
        "quit"}
ALIASES = {"stats": "results", "commands": "help", "pos": "where", "accept": "add", "tfl": "leader",
           "comehere": "come", "followme": "follow", "stopfollow": "unfollow", "who": "players",
           "nearby": "players"}


def details():
    """What each command does, for "help <command>": one private message each (200 letters at
    most), in the words a player would use."""
    return {
        "help": _("help: lists the commands. help and a command's name says what that one does, for example: help follow"),
        "status": _("status: what I'm doing (running, paused or idle), the run, its minutes and kills, my map, HP and MP."),
        "where": _("where: the map I'm on and my x, y on it."),
        "players": _("players: how many other players I can see and who they are, nearest first, with how many steps away."),
        "pet": _("pet: my pet's name, HP and MP (MP once the bot has read it in a run)."),
        "results": _("results: what this run has got so far (kills, arnebia, shards, experience), or the last run's if none is going."),
        "today": _("today: everything all of today's runs got, added up, with how many runs and minutes."),
        "bag": _("bag: how full my backpack is and how many potions of each kind I have."),
        "drop": _("drop: how much drop time I have left today."),
        "pause": _("pause: I stop where I am and hold still until you send resume. The run is not ended."),
        "resume": _("resume: I go on with the paused run."),
        "stop": _("stop: I end the run the safe way, as if you pressed Stop in Uncle Farmer."),
        "start": _("start: I start the plan I ran last. start and a plan's name starts that plan, for example: start wolves"),
        "home": _("home: I go back to where my farming started, then the run stops. If I don't know where that "
                  "was, the hearthstone takes me home."),
        "come": _("come: I walk to you. Best: press E, copy it with Shift+C and send come and what you copied. come and a map's name works too."),
        "follow": _("follow: I stay with you, help the team fight and go where you go. A Priest or Sorceress heals the team. No buffs unless you send buff. Lost, I wait and teleport to the leader."),
        "unfollow": _("unfollow: I stop following you."),
        "buff": _("buff: while I follow you I keep my buffs up. buff off stops them again. Each new follow starts without buffs."),
        "respawn": _("respawn: how I come back when I die following you: respawn crystal, map or city. I ask and "
                     "wait; sent early it counts for every death. respawn ask: ask again."),
        "add": _("add: I accept your application to join my team."),
        "leader": _("leader: I make you the leader of my team."),
        "leave": _("leave (or quit team): I leave the team I'm in."),
        "mute": _("mute: the game stops talking (only my game)."),
        "unmute": _("unmute: the game talks again."),
        "next": _("next: in a character chain, I stop here, this character counts as done today, and the next "
                  "one of the chain logs in and farms."),
        "quit": _("quit game: I close the game. Any run stops first. A plain quit means leave the team."),
        "wait": _("wait: wait 45 logs me out for 45 minutes (wait alone: the minutes set in Uncle Farmer), then "
                  "back in to farm. Turned on in Uncle Farmer's private messages settings."),
    }


# ---------------------------------------------------------------- settings and texts
def config():
    s = settings.load_app()
    return {k: s.get(k, v) for k, v in DEFAULTS.items()}


def _is_note(line: str) -> bool:
    """A line of a replies/goodbyes file that is no reply: a blank line, or a # comment."""
    return not line.strip() or line.lstrip().startswith("#")


def _lines(path: str, default: str):
    if not os.path.exists(path):
        jsonio.save_text(path, default)
    with open(path, encoding="utf-8-sig") as f:      # (utf-8-sig: a list saved in Notepad starts with a byte order mark,
        # which would be part of the first reply, or make a first line of notes look like a reply)
        return [l.strip() for l in f if not _is_note(l)]


def address(line: str, name: str, cfg: dict[str, Any]):
    """A reply line said to someone: {name} in it becomes their name; a line without it starts with
    their name when pm_call_by_name is on ("Kim, I'm away right now")."""
    if "{name}" in line:
        return line.replace("{name}", name)
    if cfg.get("pm_call_by_name", True) and name and name != "?":
        return "%s, %s" % (name, line)
    return line


def replies():
    return _lines(REPLIES_FILE, DEFAULT_REPLIES)


def goodbyes():
    return _lines(GOODBYES_FILE, DEFAULT_GOODBYES)


def save_lines(path: str, lines: Iterable[str]):
    """Rewrite a replies/goodbyes file in one atomic step: the message thread may be reading it. The player's own
    notes in the file (a blank line, a # comment) stay where they were: the window lists the replies only, so it
    gives them back without the notes (keepkeys.notes_kept). A file that can't be read just now, or isn't text,
    is written from the lines given (the log says so, and a copy of one that isn't text is kept aside)."""
    mine = [l.strip() for l in lines if l.strip()]
    with jsonio.lock_for(path):
        old: list[str] = []
        try:
            old = _file_lines(path)
        except FileNotFoundError:
            pass
        except UnicodeDecodeError:
            keepkeys.aside(path)
        except OSError as e:
            applog.write("%s can't be read to keep its notes (%s): it is written from the lines given" % (path, e),
                         "WARNING")
        jsonio.save_text(path, "\n".join(keepkeys.notes_kept(old, mine, _is_note)) + "\n")


def _file_lines(path: str) -> list[str]:
    """The lines of the file as _lines() reads them (the line ends of any kind a text file has, the byte order mark
    of Notepad dropped), notes included, without their line ends."""
    lines = keepkeys.patiently(lambda: jsonio.read_text(path, "utf-8-sig")).split("\n")
    if lines and not lines[-1]:
        lines.pop()                     # (nothing after the last line end)
    return lines


def why_it_failed(error: BaseException) -> str:
    """What a trusted player is told when a command raised: our own wording (a stop, a closed
    game) as it is; a program error's text names internals ('NoneType' object ...) and stays in the log."""
    if isinstance(error, (Stopped, AgentError)):
        return _("that didn't work: {err}", err=error)
    return _("that didn't work, the log has the details")


def parse_command(text: str):
    """(command, rest) when the whole message is a command, else None. "stop it lol" is chat."""
    words = text.strip().split()
    if not words:
        return None
    word = words[0].lower().strip("!/.,?")
    word = ALIASES.get(word, word)
    if word not in COMMANDS:
        return None
    takes_more, _help = COMMANDS[word]
    rest = " ".join(words[1:])
    if rest and not takes_more:
        return None
    if word in ("quit", "leave"):
        # "quit game" closes the game and needs the whole phrase; a plain "quit", "quit team" or
        # "leave team" means the team (a plain quit used to be taken for chat and did nothing)
        if word == "quit" and rest.lower() == "game":
            return word, ""
        if rest.lower() in ("", "team"):
            return "leave", ""
        return None
    return word, rest


def not_orders(text: str) -> list[str]:
    """A line the bot writes by itself, as it is queued: none of it may be read as a command by another of
    the player's characters that trusts this one (parse_command). A long line is cut as the agent cuts it
    (chat.parts), each part a message of its own, and one that would be a command goes behind a dash. Our
    own sentences are worded not to need it; it is there for what they quote - a name, a plan, a word that
    was typed - and for the player's own reply lines."""
    text = " ".join(text.split())
    if not any(parse_command(part) for part in chat.parts(text)):
        return [text]           # whole: the agent cuts it the same way
    lines: list[str] = []
    while text:
        mark = NOT_A_COMMAND if parse_command(chat.parts(text)[0]) else ""
        line = chat.parts(mark + text)[0]
        lines.append(line)
        text = text[len(line) - len(mark):].strip()
    return lines


# ---------------------------------------------------------------- stranger replies
T = TypeVar("T")
Ts = TypeVarTuple("Ts")


class Host(Protocol):
    """The main window's side of a Messenger (gui/mainparts/talk.py and runs.py)."""

    def run_for(self, pid: int) -> Run | None: ...
    def call(self, fn: Callable[[*Ts], T], *args: *Ts) -> T | str | None: ...
    def start_bot(self, pid: int, plan: str | None) -> str | None: ...
    def stop_bot(self, pid: int) -> None: ...
    def log(self, line: str, speak: bool = False, who: str | None = None, private: bool = False) -> None: ...
    def character(self, pid: int) -> str | None: ...
    def errand_for(self, pid: int, text: str, title: str, tell: Callable[[str], None] | None = None,
                   follows: str | None = None, home: bool = False) -> str | None: ...
    def follow_for(self, pid: int, leader: str, tell: Callable[[str], None] | None = None) -> str | None: ...
    def unfollow(self, pid: int) -> str | None: ...


def reply_delay(cfg: dict[str, Any]) -> tuple[float, float]:
    """The shortest and the longest wait, in seconds, before a stranger is answered."""
    lo, hi = (list(cfg.get("pm_delay") or []) + [0, 0])[:2]
    return lo, max(lo, hi)


class ReplyBook:
    """Who has been answered, how often, and which lines are left for them.

    Two of our replies to one person are REPLY_GAP apart at least. Their count starts over once the
    goodbye's quiet time is past, or after a silence (nothing from them, nothing from us) longer than
    that quiet time. The quiet time is never shorter than our own longest delay plus REPLY_GAP: of two
    bots answering each other, at least one then reaches its goodbye and stays quiet, whatever their
    settings."""

    def __init__(self) -> None:
        self.people: dict[str, dict[str, Any]] = {}

    def answer(self, name: str, cfg: dict[str, Any], now: float | None=None, clock: Clock = CLOCK,
               wait: float = 0.0):
        """The line for name's message now, to go in wait seconds, or None to stay silent."""
        now = now or clock.time()
        key = name.lower()
        p = self.people.get(key)
        quiet = max(cfg["pm_quiet_minutes"] * 60, reply_delay(cfg)[1] + REPLY_GAP)
        if p is None or now >= p["silent_until"] and (p["bye"] or now - p["last"] > quiet):
            p = self.people[key] = {"count": 0, "last": now, "silent_until": 0, "left": [], "bye": False,
                                    "replied": None, "waiting": False, "quiet": quiet}
        if now < p["silent_until"]:
            return None
        p["last"] = now
        if p["replied"] is not None and now - p["replied"] < REPLY_GAP:
            return None                   # too soon after the last one (or it hasn't even gone yet)
        p["count"] += 1
        if p["count"] <= cfg["pm_max_replies"]:
            if not p["left"]:
                p["left"] = replies()
                random.shuffle(p["left"])
            line = p["left"].pop() if p["left"] else None
        else:
            p["bye"], p["quiet"], p["silent_until"] = True, quiet, now + wait + quiet
            lines = goodbyes()
            line = random.choice(lines) if lines else None
        if line:
            p["replied"], p["waiting"] = now + wait, True
        return line

    def sent(self, name: str, now: float) -> None:
        """A line has gone to name: when it is our reply to them, the times count from now. (What the
        player types to them while the reply waits goes before it is due, and is not one.)"""
        p = self.people.get(name.lower())
        if p is None or not p["waiting"] or now < p["replied"]:
            return
        p["waiting"] = False
        p["replied"] = p["last"] = now
        if p["bye"]:
            p["silent_until"] = now + p["quiet"]

    def forget(self):
        self.people.clear()


# ---------------------------------------------------------------- the messenger
class Messenger(threading.Thread):
    """Private messages of one game. `host` is the main window's side of things:
    host.run_for(pid) -> Run or None, host.call(fn, *a) runs fn on the window's thread and returns
    its result, host.start_bot(pid, plan) / host.stop_bot(pid), host.log(line, speak, who),
    host.character(pid)."""

    clock: Clock = CLOCK
    busy: tuple[str, float | None, object] | None = None   # (action under way, when it should end, its run)
    asked = ""                                 # the command being answered (command)
    # `outbox` is filled by other threads (a run's `tell`, a chore) while this thread reads it: every
    # read and change of it holds this lock. One lock for all messengers: held for an instant only.
    outbox_lock = threading.RLock()

    def __init__(self, pid: int, host: Host, clock: Clock = CLOCK) -> None:
        super().__init__(daemon=True, name="unclefarmer-pm-%d" % pid)
        self.pid, self.host = pid, host
        self.clock = clock
        self.halt = threading.Event()
        self.outbox: collections.deque[tuple[int, str, str, float]] = collections.deque()   # (id, name, text, not before)
        self.book = ReplyBook()
        self.pending: set[str] = set()         # strangers with an answer already waiting
        self.away_noted: dict[str, float] = {}
        self.last_sent = 0.0
        self.link: OpenLink | None = None
        self.ready = False
        self.unsupported = False               # the game runs an agent without private messages
        self.sightings: dict[str, tuple[int, float, float, float]] = {}   # trusted player (lower case) -> (map id, x, y, when): memory only

    def stop(self) -> None:
        self.halt.set()
        if self.wait_stop is not None:
            self.wait_stop.set()

    SERVER_FOR = 60.0     # seconds a reading of this game's server is used (Switch account may change it)
    _server: tuple[str, float] | None = None

    def server(self) -> str:
        """The server this game plays on ("S1"), "" when not known: trusted entries naming a server
        count only there (trust)."""
        now = self.clock.time()
        if self._server is None or now - self._server[1] > self.SERVER_FOR:
            got = server_name(self.link) if self.link is not None else ""
            # a failed reading is asked again a few seconds on, not kept a minute: meanwhile every
            # entry naming a server would be ignored
            self._server = (got, now if got else now - self.SERVER_FOR + 5.0)
        return self._server[0]

    def trusted(self) -> trust.Trusted:
        return trust.Trusted(config()["pm_trusted"], self.server())

    # -------------------------------------------------- the loop
    def run(self):
        applog.thread("messages %d" % self.pid)
        try:
            self.link = AgentLink(pid=self.pid)
            v = self.link.send("version")
            if not v.startswith("mwagent ") or int(v.split()[1]) < AGENT_PMS:
                self.unsupported = True         # an older agent: no private messages here
                return
            self.link.send("arm")
            last = self.link.json("pms 0").get("last", 0)   # what came before we started isn't ours
            self.ready = True
            next_dialog = next_look = 0.0
            while not self.halt.is_set():
                # The agent answers this the moment a message arrives (nothing runs on a timer);
                # it comes back empty after WAIT, or sooner when a queued line is due.
                got = self.link.json("pms %d %d" % (last, int(1000 * self.wait_for())))
                last = got.get("last", last)
                for pm in got.get("pms", []):
                    if not pm.get("mine"):        # our own (agent v34): what we sent, not ours to answer
                        self.received(pm)
                self.flush()
                if self.clock.time() >= next_dialog:
                    next_dialog = self.clock.time() + 3.0
                    self.idle_invites()
                if self.clock.time() >= next_look:
                    next_look = self.clock.time() + LOOK_EVERY
                    self.note_players()
        except (AgentError, OSError, ValueError):
            pass                                # the game closed; the window starts a new one later
        except Exception as e:
            carry_on(e, "the message thread")
            applog.crash("message thread %s" % self.pid)   # a bug here must leave a traceback
        finally:
            self.ready = False
            if self.link:
                self.link.close()

    def game_in_front(self) -> bool:
        hook: Callable[[int], bool] | None = getattr(self.host, "game_in_front", None)   # not every host has it
        return bool(hook and hook(self.pid))

    def farm_start(self) -> Where | None:
        """(map, x, y) where this game's last farming run started, if the host keeps it."""
        hook: Callable[[int], Where | None] | None = getattr(self.host, "farm_start_for", None)
        return hook(self.pid) if hook else None

    def bot_log(self, line: str, speak: bool = False) -> None:
        self.say(line, speak)

    def agent(self) -> OpenLink:
        """The open link. Everything that asks the game runs on the message thread after run() opened
        it; a call before that, or after the game closed, ends like a closed game does."""
        if self.link is None:
            raise AgentError("no link to the game")
        return self.link

    def note_players(self) -> None:
        """Remember where each trusted player in view was last seen. A player walks out of view
        within a minute, and `come` sent after that found nobody; any of our games having seen
        them a little earlier is enough to walk there and look again."""
        s = self.snap()
        if not s:
            return
        trusted = self.trusted()
        here: dict[str, Any] = s.get("map") or {}
        mid: int | None = here.get("id")
        now = self.clock.time()
        entities: list[dict[str, Any]] = s.get("entities", [])
        for e in entities:
            name = (e.get("name") or "").strip().lower()
            if e.get("kind") == "player" and mid is not None and trusted.has(name, e.get("id")):
                self.sightings[name] = (mid, e["x"], e["y"], now)

    def say(self, line: str, speak: bool=False, private: bool=False) -> None:
        """private: a line with someone's message in it - shown and spoken, never written to a file."""
        self.host.log(line, speak, self.host.character(self.pid) or None, private)

    # -------------------------------------------------- arriving
    def received(self, pm: dict[str, Any]):
        cfg = config()
        name, text, pid_from = pm.get("name") or "?", pm.get("text") or "", pm.get("id", 0)
        trusted = trust.Trusted(cfg["pm_trusted"], self.server()).has(name, pid_from)
        # the player in the game's own window reads it there: shown in the log, not read out
        in_front = self.game_in_front()
        speak = not in_front and (cfg["pm_speak"] == "everyone" or (cfg["pm_speak"] == "trusted" and trusted))
        if pm.get("voice"):
            self.say(_("voice message from {name} - play it in Chat (Ctrl+T)", name=name), speak, private=True)
        else:
            self.say(_("message from {name}: {words}", name=name, words=text), speak, private=True)
        if not pid_from:
            return
        if trusted:
            # never the strangers' replies: a command (unless commands are off, or off while the
            # player is in the game's window), else at most the away note
            cmd = parse_command(text) if cfg["pm_commands"] and (cfg["pm_commands_in_front"] or not in_front) else None
            if cmd:
                self.command(pid_from, name, cmd[0], cmd[1])
                return
            run = self.host.run_for(self.pid)
            if (run and not in_front and cfg["pm_commands"] and cfg["pm_away_note"]
                    and self.clock.time() - self.away_noted.get(name.lower(), 0) > 1800):
                self.away_noted[name.lower()] = self.clock.time()
                self.send(pid_from, name, address(_("I'm away, the bot is running. Send help for commands."),
                                                  name, cfg))
            return
        mode = cfg["pm_replies"]
        if mode == "never" or (mode == "running" and not self.host.run_for(self.pid)):
            return
        if name.lower() in self.pending:
            return                              # one answer for a burst of messages
        wait = random.uniform(*reply_delay(cfg))
        line = self.book.answer(name, cfg, clock=self.clock, wait=wait)
        if line:
            self.pending.add(name.lower())
            self.send(pid_from, name, address(line, name, cfg), self.clock.time() + wait)

    def wait_for(self):
        """Seconds the next message request may wait: until the next queued line is due."""
        with self.outbox_lock:
            if not self.outbox:
                return WAIT
            due = min(max(when, self.last_sent + GAP) for _to, _n, _t, when in self.outbox)
        return min(WAIT, max(0.0, due - self.clock.time()))

    def send(self, to: int, name: str, text: str, when: float=0.0, first: bool=False, typed: bool=False):
        """Queue a line. first: a trusted player's answer goes ahead of strangers' replies. A line
        longer than the game's 200 characters is sent in parts by the agent (v35), in turn. typed: the
        player wrote it (the Chat window): it goes as it is, a command too. Every other line is the bot's
        own, and is never one another character of ours would obey (not_orders)."""
        items = [(to, name, line, when) for line in ([text] if typed else not_orders(text))]
        with self.outbox_lock:
            if first:
                self.outbox.extendleft(reversed(items))
            else:
                self.outbox.extend(items)

    def queued(self) -> list[tuple[int, str, str, float]]:
        """The lines waiting, as they are now."""
        with self.outbox_lock:
            return list(self.outbox)

    def flush(self):
        now = self.clock.time()
        with self.outbox_lock:                  # the line found is the line taken out, whoever sends meanwhile
            for i, (to, name, text, when) in enumerate(self.outbox):
                if when <= now and now - self.last_sent >= GAP:
                    del self.outbox[i]
                    break
            else:
                return
        self.pending.discard(name.lower())
        r = self.agent().send("pm %d %s" % (to, text.replace("\n", " ")))
        self.last_sent = now
        self.book.sent(name, now)
        self.say(_("message to {name}: {words}", name=name, words=text) if r == "sent"
                 else _("couldn't message {name}: {why}", name=name, why=r), private=True)

    # -------------------------------------------------- trusted players
    def command(self, to: int, name: str, word: str, rest: str):
        self.say(_("{name} asks: {what}", name=name, what=(word + " " + rest).strip()), private=True)
        still = self.still_on()
        if still and word not in FREE:
            self.send(to, name, _("Busy, one command at a time. Still on: {what}.", what=still), first=True)
            return
        self.asked = word
        try:
            answer = getattr(self, "cmd_" + word)(to, name, rest)
        except Exception as e:          # an answer must never take the messenger down
            carry_on(e, "a private command")
            applog.crash("pm command %s" % word)
            answer = why_it_failed(e)
        if answer:
            self.send(to, name, answer, first=True)

    def snap(self) -> dict[str, Any] | None:
        s = self.agent().json("mem")
        return s if jsonio.is_object(s) and s.get("ok") else None

    def cmd_help(self, to: int, name: str, rest: str) -> str | None:
        word = rest.strip().lower().strip("!/.,?")
        if not word:
            hint = _("Send help and a command's name to hear what it does, for example: help follow")
            with self.outbox_lock:              # one go: another thread's answer can't land between the two
                self.send(to, name, hint, first=True)        # right after the list, ahead of other replies:
                self.send(to, name, _("Commands: {list}", list=", ".join(COMMANDS)), first=True)  # queued before it
            return None
        word = ALIASES.get(word) or word
        if word == "quit" or word.startswith("quit "):
            word = "quit"
        text = details().get(word)
        if text is None:
            return _("No command called {word}. Send help for the list.", word=rest.strip()[:40])
        names = [a for a, w in ALIASES.items() if w == word]
        return text + (" " + _("Also: {names}", names=", ".join(names)) if names else "")

    def cmd_status(self, to: int, name: str, rest: str) -> str | None:
        s = self.snap()
        if not s:
            return _("Not logged in.")
        me = s["self"]
        run = self.host.run_for(self.pid)
        # (by our own maximum, as the bot's potions go: what a Swift beast adds is empty)
        bot = run.bot if run else None
        hp = min(100, int(100 * me.get("hp", 0) / max(1, me.get("maxhp", 1) - getattr(bot, "swift_hp", 0))))
        vit: dict[str, Any] = me.get("vitals") or {}
        sheet: dict[str, Any] = me.get("sheet") or {}
        mp: int = vit.get("mp", sheet.get("mp", -1))
        maxmp: int = getattr(bot, "maxmp", 0) or sheet.get("maxmp", 0)
        mp_part = ", MP %d%%" % min(100, int(100 * mp / maxmp)) if mp >= 0 and maxmp else ""
        where = s["map"]["name"]
        p = nearby.pet(s)
        if p and p["maxhp"]:
            mp_part += _(", pet HP {pct}%", pct=int(100 * p["hp"] / p["maxhp"]))
        if run:
            mins = int((self.clock.time() - run.started) / 60) if getattr(run, "started", 0) else 0
            kills = run.tally.result()["kills"] if run.tally else 0
            state = _("paused") if run.bot and run.bot.paused.is_set() else _("running")
            return _("{state} {what} for {m} min on {map}, HP {hp}%{mp}, {k} kills", state=state, what=run.title,
                     m=mins, map=where, hp=hp, mp=mp_part, k=kills)
        return _("Idle on {map}, HP {hp}%{mp}.", map=where, hp=hp, mp=mp_part)

    def cmd_players(self, to: int, name: str, rest: str) -> str | None:
        s = self.snap()
        if not s:
            return _("Not logged in.")
        return _("On {map}: {who}", map=s["map"]["name"], who=nearby.players_text(s))

    def cmd_pet(self, to: int, name: str, rest: str) -> str | None:
        s = self.snap()
        if not s:
            return _("Not logged in.")
        return nearby.pet_text(s)

    def cmd_where(self, to: int, name: str, rest: str) -> str | None:
        s = self.snap()
        if not s:
            return _("Not logged in.")
        return _("{map} at {x}, {y}", map=s["map"]["name"], x=int(s["self"]["x"]), y=int(s["self"]["y"]))

    def drop_now(self) -> int | None:
        """Seconds of today's drop time left, from this game's sheet; None until it has said."""
        s: dict[str, Any] = self.snap() or {}
        me: dict[str, Any] = s.get("self") or {}
        return stats.drop_left(me.get("sheet"))

    def cmd_results(self, to: int, name: str, rest: str) -> str | None:
        run = self.host.run_for(self.pid)
        if run and run.tally:
            return _("This run: {r}", r=stats.short(run.tally.result(), run.tally.drop_left))
        past = stats.runs(self.host.character(self.pid) or "")      # its own results file (its key)
        return _("Last run: {r}", r=stats.short(past[-1], self.drop_now())) if past else _("No results yet.")

    def cmd_today(self, to: int, name: str, rest: str) -> str | None:
        who = self.host.character(self.pid) or ""
        since = stats.day_bounds(stats.game_day_of(time.time()))[0]    # the game's day: from 00:00 GMT
        rs = stats.runs(who, since)
        run = self.host.run_for(self.pid)
        if run and run.tally:
            rs += [r for r in run.tally.live_results() if r["kind"] == stats.FARMING]
        if not rs:
            return _("Nothing today yet.")
        t = stats.add_up(rs)
        return _("Today, {n} runs: {r}", n=t["runs"], r=stats.short(t, self.drop_now()))

    def cmd_bag(self, to: int, name: str, rest: str) -> str | None:
        got = self.agent().json("mem bag")
        rows: list[dict[str, Any]] = got if jsonio.is_array(got) else []
        pots = ["%s %d" % (r["name"], r["count"]) for r in rows if "potion" in (r.get("name") or "").lower()]
        s: dict[str, Any] = self.snap() or {}
        me: dict[str, Any] = s.get("self") or {}
        sheet: dict[str, Any] = me.get("sheet") or {}
        load = (_("load {a} of {b}", a=sheet["load"], b=sheet["maxload"]) + ", ") if sheet.get("maxload") else ""
        return load + (", ".join(pots[:6]) if pots else _("no potions"))

    def cmd_drop(self, to: int, name: str, rest: str) -> str | None:
        s: dict[str, Any] = self.snap() or {}
        me: dict[str, Any] = s.get("self") or {}
        sheet: dict[str, Any] = me.get("sheet") or {}
        left = stats.drop_left(sheet)
        if left is None:
            return _("Drop time not read yet.")
        return _("Drop time left: {h} h {m} min", h=left // 3600, m=left % 3600 // 60)

    def cmd_pause(self, to: int, name: str, rest: str) -> str | None:
        run = self.host.run_for(self.pid)
        if not run or not run.bot:
            return _("The bot isn't running.")
        run.bot.paused.set()
        return _("Paused. Send resume to go on.") + self._fusion_note()

    def _fusion_note(self) -> str:
        """On a map poisoned all over, or farming a danger zone on it: how long the fusion beast lasts,
        after a pause, stop or come."""
        run = self.host.run_for(self.pid)
        bot = getattr(run, "bot", None) if run else None
        note = poisonmap.pm_note(bot) or hazards.pm_note(bot)
        return " " + note[:1].upper() + note[1:] if note else ""   # (after a full stop)

    def cmd_resume(self, to: int, name: str, rest: str) -> str | None:
        run = self.host.run_for(self.pid)
        if not run or not run.bot:
            return _("The bot isn't running.")
        run.bot.paused.clear()
        return _("Going on.")

    def cmd_next(self, to: int, name: str, rest: str) -> str | None:
        """Run, Character chain: the running character is done for the day, the next one comes."""
        chain_next: Callable[[int], str | None] | None = getattr(self.host, "chain_next", None)
        if chain_next is None or not self.host.run_for(self.pid):
            return _("No character chain is going in this game.")
        answer = self.host.call(chain_next, self.pid)
        return answer if isinstance(answer, str) else _("No character chain is going in this game.")

    def cmd_stop(self, to: int, name: str, rest: str) -> str | None:
        if not self.host.run_for(self.pid):
            if self.busy is not None and self.busy[0] == "wait" and self.wait_stop is not None:
                self.wait_stop.set()         # a wait this thread is holding with no run: ended where it is
                return _("Ending the wait: the character stays logged out until it is logged back in.")
            chain_active: Callable[[int], bool] | None = getattr(self.host, "chain_active", None)
            if chain_active is not None and self.host.call(chain_active, self.pid) is True:
                self.host.call(self.host.stop_bot, self.pid)     # between two characters: the chain itself
                return _("Stopping the character chain.")
            transfer_active: Callable[[int], bool] | None = getattr(self.host, "transfer_active", None)
            if transfer_active is not None and self.host.call(transfer_active, self.pid) is True:
                self.host.call(self.host.stop_bot, self.pid)     # between its two halves: the transfer itself
                return _("Stopping the arnebia transfer.")
            looking: Callable[[int], bool] | None = getattr(self.host, "looking_at_game", None)
            if looking is not None and self.host.call(looking, self.pid) is True:
                self.host.call(self.host.stop_bot, self.pid)     # a lost run's silent game: not carried on
                return _("Stopping.")
            return _("The bot isn't running.")
        note = self._fusion_note()
        self.host.call(self.host.stop_bot, self.pid)
        return _("Stopping.") + note

    def cmd_start(self, to: int, name: str, rest: str) -> str | None:
        if self.host.run_for(self.pid):
            return _("Already running.")
        return self.host.call(self.host.start_bot, self.pid, rest.strip() or None)

    def cmd_mute(self, to: int, name: str, rest: str) -> str | None:
        if self.agent().send("speech off") != "off":
            return _("Couldn't.")
        self._speech_chosen("off")
        return _("The game is quiet.")

    def cmd_unmute(self, to: int, name: str, rest: str) -> str | None:
        if self.agent().send("speech on") != "on":
            return _("Couldn't.")
        self._speech_chosen("on")
        return _("The game talks again.")

    def _speech_chosen(self, want: str) -> None:
        """Tell the window the game was muted or unmuted by hand, as Ctrl+M and Ctrl+U do: a run that
        muted the game doesn't switch the speech back on at its end against it."""
        chosen: Callable[[int, str], None] | None = getattr(self.host, "speech_chosen", None)
        if chosen is not None:
            self.host.call(chosen, self.pid, want)

    RUN_END_WAIT = 20.0   # seconds a quit waits for the stopped run to write its results before closing the game

    def cmd_quit(self, to: int, name: str, rest: str) -> str | None:
        if self.host.run_for(self.pid):
            self.host.call(self.host.stop_bot, self.pid)
        self.send(to, name, _("Closing the game."))
        self.flush_now()
        end = self.clock.time() + self.RUN_END_WAIT
        while self.host.run_for(self.pid) is not None and self.clock.time() < end:
            self.clock.sleep(0.5)      # its end (results, place) is written with the game still open
        r = self.agent().send("closegame")
        return None if r == "closing" else _("Couldn't close it: {why}", why=r)

    # chores that press keys: done by the running bot between steps, or right here when idle
    def cmd_home(self, to: int, name: str, rest: str) -> str | None:
        """Back to where farming started: the running farm's own start (its end goes there, walking
        and riding as travel does), else where this game's last farming run started (an errand of
        its own, as `come` is). The hearthstone only when neither is known."""
        run = self.host.run_for(self.pid)
        bot = getattr(run, "bot", None) if run else None
        place = getattr(bot, "start_place", None) if run and not getattr(run, "walk", False) else None
        if place:
            def gave_up(line: str) -> None:     # (the way back got stuck: whoever asked hears it too)
                self.send(to, name, _("Stopped: {why}", why=line), first=True)

            def back(b: Bot):
                b.end_place = ("place", place[0], [place[1], place[2]])
                b.__dict__["home_asker"] = gave_up
                done = Stopped(_("going back to where farming started, as {name} asked", name=name))
                done.asked = True          # asked for: not the end of farming (no closing the game)
                done.final = True          # asked once: no task may pass over it and go on
                raise done
            return self.chore(back, _("Going back to where farming started."), to, name)
        place = None if run else self.farm_start()
        if place:
            def tell(text: str):
                self.send(to, name, text, first=True)
            spot: tuple[float, float] = (place[1], place[2])
            zone = zonewalk.zone_at(place[0], spot)        # (the farm began inside a danger zone)
            if zone is not None:                           # a message never walks in: nothing would watch
                spot = zonewalk.beside(place[0], spot) or spot
            text = "go %d at %d,%d" % (place[0], spot[0], spot[1])
            busy = self.host.call(self.host.errand_for, self.pid, text, _("going back to where farming started"),
                                  tell, None, True)        # (home: never into Polson without the talent)
            if busy:
                return busy
            if zone is not None:
                return _("Going back to where farming started, to the edge of {zone}.", zone=zone.name)
            return _("Going back to where farming started.")

        def job(b: Bot):
            # stone: asked - a trusted player sent `home`: no stones box
            ok = b.go_home(tries=2)
            self.send(to, name, _("I'm home.") if ok else _("The hearthstone didn't work."))
            if ok and b is not self.idle_bot_ref:
                done = Stopped(_("went home as {name} asked", name=name))
                done.asked = True
                done.final = True
                raise done
        return self.chore(job, _("Going home."), to, name)

    def cmd_come(self, to: int, name: str, rest: str) -> str | None:
        """come, come <map>, or come <the location key E's text, copied with Shift+C>."""
        mid, cell = follow.parse_location(rest)
        if rest.strip() and mid is None:
            return _("I can't tell the map from that. Press E in the game, copy it with Shift+C and send: "
                     "come <what you copied>")

        def closer(bot: Bot):
            self.send(to, name, follow.come_to(bot, name, mid, cell), first=True)

        def job(bot: Bot):
            closer(bot)
            short = getattr(bot, "come_short", False)       # (our walk to them gave up: follow.come_to)
            done = Stopped(_("couldn't get to {npc}", npc=name) if short else
                           _("went to {name} as they asked", name=name))
            done.stay = True              # the run ends beside them, not at its end place
            done.normal_end = not short   # called and there: no alarm (stuck on the way is trouble)
            done.friend = name            # (a secret room isn't left when they are in it with us)
            done.final = True             # asked once: no task may pass over it and go on
            raise done

        def tell(text: str):
            self.send(to, name, text, first=True)
        run = self.host.run_for(self.pid)
        if run and getattr(run, "follows", None) == name.lower():
            # already following them: walk up and keep following (ending the run here stopped
            # the following they had asked for)
            return self.chore(closer, _("Coming."), to, name)
        if run:
            answer = _("Coming.") + self._fusion_note()
            return self.chore(job, answer, to, name)    # the running bot goes, then stops there
        # idle: a run of its own, so it can be stopped like any other and this thread stays free
        text = 'come "%s"' % name + (" %d" % mid if mid else "") + (" at %d,%d" % cell if cell and mid else "")
        busy = self.host.call(self.host.errand_for, self.pid, text, _("going to {name}", name=name), tell)
        return busy or _("Coming.")

    def cmd_follow(self, to: int, name: str, rest: str) -> str | None:
        def tell(text: str):
            self.send(to, name, text, first=True)
        return self.host.call(self.host.follow_for, self.pid, name, tell)

    def cmd_unfollow(self, to: int, name: str, rest: str) -> str | None:
        return self.host.call(self.host.unfollow, self.pid)

    def cmd_buff(self, to: int, name: str, rest: str) -> str | None:
        """Buffs while following: off unless asked for, "buff" turns them on, "buff off" off."""
        word = rest.strip().lower()
        if word not in ("", "on", "off", "stop", "no"):
            return _("Send buff, or buff off.")
        run = self.host.run_for(self.pid)
        bot = getattr(run, "bot", None) if run else None
        if not run or not getattr(run, "follows", None) or bot is None:
            return _("I'm not following anyone. Send follow first, then buff.")
        bot.follow_buffs = word in ("", "on")
        return _("Buffs on.") if bot.follow_buffs else _("Buffs off.")

    RESPAWN_WORDS = {"crystal": "crystal", "crystals": "crystal", "c": "crystal", "map": "map", "here": "map",
                     "m": "map", "city": "city", "town": "city", "ask": "ask"}

    def cmd_respawn(self, to: int, name: str, rest: str) -> str | None:
        """How a follower comes back after a death: the answer to its question, or (sent while
        alive) the rule for every death in this follow. "ask" drops that rule."""
        how = self.RESPAWN_WORDS.get(rest.strip().lower())
        if how is None:
            return _("Send respawn crystal, respawn map or respawn city.")
        run = self.host.run_for(self.pid)
        bot = getattr(run, "bot", None) if run else None
        if not run or not getattr(run, "follows", None) or bot is None:
            return _("I'm not following anyone. Send follow first.")
        if how == "ask":
            bot.follow_respawn = None
            return _("I'll ask you after each death.")
        if getattr(bot, "respawn_asked", False):
            bot.respawn_answer = how
            return {"crystal": _("Respawning with Resurrection Crystals."), "map": _("Respawning on this map."),
                    "city": _("Respawning in the city.")}[how]
        bot.follow_respawn = how
        return {"crystal": _("If I die, I'll respawn with Resurrection Crystals."),
                "map": _("If I die, I'll respawn on the map."),
                "city": _("If I die, I'll respawn in the city.")}[how]

    def cmd_add(self, to: int, name: str, rest: str) -> str | None:
        return self.chore(lambda bot: self.send(to, name, team.accept_application(bot, name)[1]),
                          _("Looking for your application."), to, name)

    def cmd_leader(self, to: int, name: str, rest: str) -> str | None:
        return self.chore(lambda bot: self.send(to, name, team.make_leader(bot, name)[1]), None, to, name)

    def cmd_leave(self, to: int, name: str, rest: str) -> str | None:
        return self.chore(lambda bot: self.send(to, name, team.leave(bot)[1]), None, to, name)

    def still_on(self) -> str | None:
        """The action under way ("wait (12 min left)"), or None. One the run ended before doing
        (its run is gone or another) is over."""
        if self.busy is None:
            return None
        word, ends, run = self.busy
        if run is not self.host.run_for(self.pid):
            self.busy = None
            return None
        if ends is None:
            return word
        waited = getattr(run, "bot", None) if run is not None else self.wait_bot or self.idle_bot_ref
        if logout.account_held(waited):
            # a wait over that stays out, its account or window in use: no minutes are left to tell
            if logout.window_held(waited):
                return _("{what} (waiting for its window to be free)", what=word)
            return _("{what} (waiting for its account)", what=word)
        left = max(1, int((ends - self.clock.time()) / 60 + 0.99))
        return _("{what} ({n} min left)", what=word, n=left)

    def cmd_wait(self, to: int, name: str, rest: str) -> str | None:
        cfg = config()
        if not cfg["pm_wait"]:
            return _("That command is turned off in Uncle Farmer's Private messages settings.")
        minutes = logout.minutes_in(rest, int(cfg["pm_wait_minutes"]))
        if minutes is None:
            return _("Send wait and 1 to 999 minutes, for example: wait 45")
        run = self.host.run_for(self.pid)
        going_on = bool(run and run.bot)

        def tell(text: str) -> None:
            self.send(to, name, text, first=True)
            self.say(text)

        def job(bot: Bot) -> None:
            # the answer goes before the character leaves: sent by this thread's own loop (a run's
            # bot does the job on its thread, and the link is this thread's)
            end = self.clock.time() + 6
            while any(n == name for _t, n, _x, _w in self.queued()) and self.clock.time() < end:
                self.clock.wait(bot.stop_event, 0.2)
            bot.account_wait = lambda: self.account_wait(bot)
            logout.wait_out(bot, minutes, name, tell)

        if going_on:
            self.chore(job, None, to, name, ends=self.clock.time() + minutes * 60)
            return _("Got it: logging out for {n} minutes, then back to farming.", n=minutes)
        # its own connection: this thread's one is held up to a second at a time by the message read, and
        # every read or key of the log-out and log-in would wait for it
        try:
            own = AgentLink(pid=self.pid)
        except (AgentError, OSError):
            return _("Not logged in.")
        handed = False                       # the wait's thread closes it once it has it
        mine: tuple[str, float | None, Any] | None = None
        try:
            bot = self.idle_bot(own)
            if bot is None:
                return _("Not logged in.")
            stop = self.wait_stop = threading.Event()
            bot.stop_event = stop                # Uncle Farmer closing, or a "stop" message, ends the wait
            if self.halt.is_set():
                stop.set()
            self.send(to, name, _("Got it: logging out for {n} minutes, then back in.", n=minutes), first=True)
            self.flush_now()
            mine = self.busy = ("wait", self.clock.time() + minutes * 60, None)
            self.wait_bot = bot                  # (Uncle Farmer's Stop finds it while it goes)
            self.start_wait(job, bot, own, mine)
            handed = True
        finally:
            if not handed:
                own.close()
                self.wait_bot = None
                if mine is not None and self.busy is mine:
                    self.busy = None
        return None

    def account_wait(self, bot: Bot) -> str | None:
        """Why a wait that is over can't log its character back in yet, as the window sees it (its account
        is in use on its server): "" when it can, None when the window can't tell just now."""
        ask: Callable[[int, str, object], tuple[str] | None] | None = getattr(self.host, "account_wait_for", None)
        if ask is None:
            return None
        answer = self.host.call(ask, self.pid, str(getattr(bot, "profile_key", None) or ""), bot)
        return answer[0] if isinstance(answer, tuple) else None

    def start_wait(self, job: Callable[[Bot], object], bot: Bot, own: OpenLink,
                   mine: tuple[str, float | None, Any]) -> None:
        """Run a wait on its own thread, which closes its connection however the wait ends."""
        def work() -> None:
            # its own thread: this one goes on reading messages, so "Busy" and "stop" are answered
            try:
                job(bot)
            except Stopped as e:
                self.say(str(e), True)
            except Exception as e:
                carry_on(e, "a private wait")
                applog.crash("pm wait %s" % self.pid)
            finally:
                own.close()
                if self.wait_bot is bot:
                    self.wait_bot = None
                if self.busy is mine:          # (a run that began meanwhile freed it, and may have its own action under way)
                    self.busy = None
        threading.Thread(target=work, daemon=True, name="unclefarmer-pm-wait-%d" % self.pid).start()

    idle_bot_ref: Bot | None = None
    wait_stop: threading.Event | None = None   # ends a wait this thread started while no run was going
    wait_bot: Bot | None = None                # ... and its bot, while that wait goes

    def chore(self, job: Callable[[Bot], object], first: str | None, to: int, name: str,
              ends: float | None = None) -> str | None:
        """A running bot does it between two steps; with no run, this thread does it now. Until
        it is done, other actions are answered "Busy" (ends: when it should be over, if known)."""
        run = self.host.run_for(self.pid)
        if run and run.bot:
            word = self.asked or "?"
            self.busy = (word, ends, run)

            def done_then_free(bot: Bot) -> None:
                try:
                    job(bot)
                finally:
                    if self.busy and self.busy[2] is run:
                        self.busy = None
            run.bot.requests.put(done_then_free)
            return first
        bot = self.idle_bot()
        if bot is None:
            return _("Not logged in.")
        if first:
            self.send(to, name, first)
            self.flush_now()
        job(bot)
        return None

    def idle_bot(self, link: OpenLink | None = None) -> Bot | None:
        """A bot on this messenger's own connection (or on the given one), for chores while no run is going."""
        s = self.snap()
        if not s:
            return None
        name = s["self"]["name"]
        # the character's own profile: the game list's key when it is this character, else one
        # from this reading (the name alone would load the old name-only file, which stops
        # changing once the character's own profile is saved)
        # with the game's server: without it the key named no saved file (Name--S1--<id>.json), the
        # default settings were used and "wait" didn't know the character's account
        here = settings.live_profile(name, s["self"].get("id"), self.server())
        key = self.host.character(self.pid)
        if not key or not settings.is_profile_of(here, key):
            key = here                  # the list's key named another character (or none)
        profile = settings.load_profile(key)
        b = Bot(link or self.agent(), profile, self.bot_log, threading.Event(),
                clock=self.clock)
        b.character, b.profile_key = name, key
        b.trusted = self.trusted()
        b.locate = getattr(self.host, "locate", None)         # the window has these; test hosts may not
        b.last_seen = getattr(self.host, "last_seen", None)
        self.idle_bot_ref = b
        return b

    def flush_now(self) -> None:
        end = self.clock.time() + 6
        while self.outbox and self.clock.time() < end:
            self.flush()
            self.clock.sleep(0.2)

    # -------------------------------------------------- invites while no bot runs
    def idle_invites(self) -> None:
        cfg = config()
        if not cfg["pm_accept_invites"] or self.host.run_for(self.pid):
            return                              # a running bot handles its own popups
        d = self.agent().json("dialog")
        if not jsonio.is_object(d) or not d.get("ok") or not d.get("open"):
            return
        top: dict[str, Any] = d.get("top") or {}
        rows: list[list[dict[str, Any] | None]] = top.get("rows", [])
        texts: list[str] = [e.get("text") or e.get("raw") or "" for row in rows for e in row if e]
        inv = team.invite_in(texts)
        if inv and trust.Trusted(cfg["pm_trusted"], self.server()).has(inv[0], link=self.link):
            bot = self.idle_bot()
            if bot and team.accept_invite(bot):
                self.say(_("joined {who}'s team ({team}): {who} is trusted", who=inv[0], team=inv[1]), True)
