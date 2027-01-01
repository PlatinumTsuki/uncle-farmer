"""Game chat while the bot farms: read every channel and write to any, without touching the keys.

The agent (v32) keeps the chat channels' lines in its memory (`chat`) and sends a line through the
game's own sender (`say`), the way the game does when the player types one - no chat box opens and
no key is pressed, so the bot's keys and the chat never get in each other's way.

Chat lives in memory only, as private as the game's own chat box: a few hundred lines per game,
never written to a file or a log, and gone when Uncle Farmer closes. Private messages are the Messenger's
(messages.py): they show here too, but it is the Messenger that speaks and sends them.

A private message we send carries only the other player's id. Their name comes from what the game
has shown since it was opened (`players`, agent 85), else from what the player typed to begin the
conversation, else from an earlier session (playernames, the only thing kept on the disk: ids and
names, never a message). That last one is shown and nothing more: who a message goes to is never
decided by it.

A player can be in several international rooms and several private channels at once (the game's
"switch channel"). From agent 79 each of their lines carries its room, so every room has a buffer
of its own ("5@10": International, room 10) beside the channel's, which has them all.
"""

from __future__ import annotations

import collections
import threading
import time
import winsound
from collections.abc import Callable
from typing import Any

from . import jsonio, playernames
from .i18n import N_, _
from .link import CHOSEN_SERVERS, AgentError, AgentLink

AGENT_CHAT = 32
AGENT_VOICE = 42           # voice messages: the "voice" of chat and pms rows, `voice play/record/send`
AGENT_ROOMS = 79           # each international and private-channel line's room, the joined rooms, `sayin`
AGENT_PLAYERS = 85         # `players`: every name the game has shown, with its id and server
ROOM_CHANNELS = ("5", "6")    # International and the private channel: a player can be in several rooms of each
VOICE_CHANNELS = ("3", "4")   # the game sends voice to Gang and Team, and in private messages
KEEP = 500                 # the All buffer: the channels (notices and private messages left out)
KEEP_EACH = 300            # each channel's own buffer
KEEP_PRIVATE = 1000        # every private conversation together
WAIT_MS = 1000
# The agent drops a connection that has been quiet for 120 s (StateServer.IDLE_MS). The sending
# connection is quiet whenever the player only reads, and the next send or play then went into the
# closed connection ("[WinError 10053] An established connection was aborted"). One quiet this long
# is replaced before it is used, so a line is never sent into a dead connection, nor sent twice.
SENDER_IDLE = 90.0

# outgoing number -> name; a channel arrives as three times its number. The private channel is a
# channel players join, like the international rooms; private messages (one player to another) are
# something else: the Messenger's, kept under PRIVATE.
CHANNELS: "collections.OrderedDict[int, str]" = collections.OrderedDict([
    (0, N_("Global")), (1, N_("Map")), (2, N_("Nearby")), (3, N_("Gang")), (4, N_("Team")),
    (5, N_("International")), (6, N_("Private channel")),
])
CHANNEL_KEYS = [str(k) for k in CHANNELS]
PRIVATE = "private"
NOTICE = "notice"          # the game's broadcasts on other numbers: loot, events, team recruiting
Line = dict[str, Any]      # one chat line: {"when", "channel", "name", "text", "mine"} and maybe more
SPEAK_DEFAULT = ["4", "3", "2"]     # team, gang, nearby (private messages: the Messenger's setting)


MOST = 200                 # the game's chat box; the agent (v35) sends a longer text in parts


def parts(text: str) -> list[str]:
    """The parts a text is sent in, as the agent cuts it: at the last space before 200 characters."""
    out: list[str] = []
    rest = " ".join(text.split())
    while len(rest) > MOST:
        cut = rest.rfind(" ", 0, MOST + 1)
        if cut < MOST // 2:
            cut = MOST
        out.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        out.append(rest)
    return out


def channel_of(incoming: int) -> str:
    """The channel key ("0".."5") of an incoming number, or NOTICE."""
    if incoming % 3 == 0 and incoming // 3 in CHANNELS:
        return str(incoming // 3)
    return NOTICE


def room_key(channel: str, room: int) -> str:
    """One room's buffer key: "5@10" is the international room 10."""
    return "%s@%d" % (channel, room)


def is_room(key: str) -> bool:
    return "@" in key


def room_of(key: str) -> tuple[str, int]:
    """("5", 10) for "5@10"."""
    channel, _at, room = key.partition("@")
    return channel, int(room) if room.isascii() and room.isdigit() else 0


def room_name(channel: str, room: int, name: str | None) -> str:
    """"International: French", or "International: room 10" while the game hasn't named it."""
    return _("{channel}: {room}", channel=channel_name(channel), room=name or _("room {n}", n=room))


def line_key(line: Line) -> str | None:
    """The room buffer a line belongs to, or None (a line of any other channel, or from an older agent)."""
    return room_key(line["channel"], line["room"]) if line.get("room") else None


def place_of(line: Line) -> str:
    """Where a line was said: its channel, and its room when it has one."""
    if line.get("room"):
        return room_name(line["channel"], line["room"], line.get("room_name"))
    return channel_name(line["channel"])


def channel_name(key: str) -> str:
    if is_room(key):
        channel, room = room_of(key)
        return room_name(channel, room, None)
    if key == PRIVATE:
        return _("Private messages")
    if key == NOTICE:
        return _("Notice")
    return _(CHANNELS.get(int(key), str(key)))


class Feed(threading.Thread):
    """One game's chat. `on_line(feed, line)` is called (on this thread) for each new line:
    {"when", "channel", "name", "text", "mine"}, and "voice" (its name in the game) for a voice message."""

    def __init__(self, pid: int, on_line: Callable[["Feed", Line], None] | None = None,
                 on_names: Callable[["Feed"], None] | None = None) -> None:
        super().__init__(daemon=True, name="unclefarmer-chat-%d" % pid)
        self.pid = pid
        self.on_line = on_line
        self.on_names = on_names      # called (on this thread) when the name of someone written with is learnt
        self.lines: collections.deque[Line] = collections.deque(maxlen=KEEP)   # every channel but the notices
        self.buffers: collections.defaultdict[str, collections.deque[Line]] = collections.defaultdict(
            lambda: collections.deque(maxlen=KEEP_EACH))
        self.buffers[PRIVATE] = collections.deque(maxlen=KEEP_PRIVATE)
        self.ids: dict[str, int] = {}                 # player name (lower case) -> id, as the game showed them: memory only
        self.known: dict[int, str] = {}               # id -> name, as the game showed them since it was opened
        self.begun: dict[int, str] = {}               # id -> what was typed to begin a conversation (a name, or the id)
        self.server = ""                              # "S1", once the agent has told it
        self.room = 0
        self.halt = threading.Event()
        self.unsupported = False
        self.link: AgentLink | None = None
        self.send_lock = threading.Lock()
        self.sender: AgentLink | None = None
        self.sender_used = 0.0        # time.monotonic() of the sending connection's last answer
        self.version = 0
        self.voice_parts = 0
        self.room_names: dict[str, str] = {}      # room key -> its name, once the game has shown it
        self.room_keys: list[str] = []            # every room joined or heard from, in the order met
        self.current_rooms: dict[str, str] = {}   # "5"/"6" -> the room the game has up

    def stop(self) -> None:
        self.halt.set()

    def buffer(self, key: str) -> list[Line]:
        """The lines of one buffer: "all", or a channel key."""
        return list(self.lines) if key == "all" else list(self.buffers.get(key, ()))

    def rooms(self) -> list[str]:
        """Every room's key, International's first, each channel's in the order they were met."""
        return sorted(self.room_keys, key=lambda k: ROOM_CHANNELS.index(room_of(k)[0]))

    def room_label(self, key: str) -> str:
        channel, room = room_of(key)
        return room_name(channel, room, self.room_names.get(key))

    def place(self, key: str) -> str:
        """A buffer's or a sending target's name: a channel, or one room with its name."""
        return self.room_label(key) if is_room(key) else channel_name(key)

    def note_room(self, key: str) -> None:
        if key not in self.room_keys:
            self.room_keys.append(key)

    def note_rooms(self, rows: list[dict[str, Any]]) -> None:
        """The agent's "rooms": every joined room, its name once the game has shown it, and the one up."""
        for r in rows:
            channel, room = str(r.get("channel")), int(r.get("id") or 0)
            if channel not in ROOM_CHANNELS or room <= 0:
                continue
            key = room_key(channel, room)
            self.note_room(key)
            if r.get("current"):
                self.current_rooms[channel] = key
            name = r.get("name")
            if name and self.room_names.get(key) != name:
                self.room_names[key] = name
                for line in self.buffers.get(key, ()):
                    line["room_name"] = name        # the lines heard before the game named it

    def add(self, channel: str, name: str, text: str, mine: bool = False, to: str | None = None, peer_id: int = 0,
            voice: str | None = None, room: int = 0) -> None:
        line: Line = {"when": time.time(), "channel": channel, "name": name, "text": text, "mine": mine}
        if room and channel in ROOM_CHANNELS:
            key = room_key(channel, room)
            line["room"] = room
            if key in self.room_names:
                line["room_name"] = self.room_names[key]
            self.note_room(key)
            self.buffers[key].append(line)
        if to:
            line["to"] = to
        if voice:
            line["voice"] = voice
        if channel == PRIVATE:
            # who the conversation is with: the other player, whichever way the message went
            line["peer"] = to or name
            line["peer_id"] = peer_id or self.ids.get((to or name or "").lower(), 0)
        if channel != NOTICE and self.server:       # (a player's name is someone else's on the other server)
            line["server"] = self.server
        if channel not in (NOTICE, PRIVATE):
            # All is the channels': notices would push real chat out of it, and private messages
            # have their own tab, one conversation per person
            self.lines.append(line)
        self.buffers[channel].append(line)
        if self.on_line:
            self.on_line(self, line)

    def run(self) -> None:
        try:
            self.link = AgentLink(pid=self.pid)
            v = self.link.send("version")
            if not v.startswith("mwagent ") or int(v.split()[1]) < AGENT_CHAT:
                self.unsupported = True        # an older agent: restart the game for chat
                return
            self.version = int(v.split()[1])
            last = self.link.json("chat 0").get("last", 0)       # only what comes from now on
            last_pm = self.link.json("pms 0").get("last", 0)
            last_name = 0                     # the names from before we started count too
            while not self.halt.is_set():
                got = self.link.json("chat %d %d" % (last, WAIT_MS))
                last = got.get("last", last)
                self.room = got.get("room", self.room)
                self.note_rooms(got.get("rooms") or [])
                for c in got.get("chat", []):
                    self.add(channel_of(c.get("channel", -1)), c.get("name") or "", c.get("text") or "",
                             voice=c.get("voice"), room=int(c.get("room") or 0))
                if self.version >= AGENT_PLAYERS:
                    names = self.link.json("players %d" % last_name)
                    last_name = names.get("last", last_name)
                    self.note_names(names)
                pms = self.link.json("pms %d" % last_pm)
                last_pm = pms.get("last", last_pm)
                for pm in pms.get("pms", []):
                    if pm.get("id") and pm.get("name"):
                        self.ids[pm["name"].lower()] = pm["id"]
                        if self.version < AGENT_PLAYERS:
                            self.known[pm["id"]] = pm["name"]
                    if pm.get("mine"):
                        # what this character sent, in the game or from here: the other side's id and name
                        self.add(PRIVATE, "", pm.get("text") or "", mine=True,
                                 to=pm.get("name") or str(pm.get("id") or "?"), peer_id=pm.get("id") or 0,
                                 voice=pm.get("voice"))
                    else:
                        self.add(PRIVATE, pm.get("name") or "", pm.get("text") or "", peer_id=pm.get("id") or 0,
                                 voice=pm.get("voice"))
        except (AgentError, OSError, ValueError):
            pass                              # the game closed
        finally:
            if self.link:
                self.link.close()

    def note_names(self, got: dict[str, Any]) -> None:
        """The agent's `players`: names the game has shown, the oldest first, all from one server."""
        server = CHOSEN_SERVERS.get(got.get("server") or 0, "")
        if server and server != self.server:
            if self.server:                   # another server's ids are other players
                self.known.clear()
                self.begun.clear()
                self.ids.clear()
            else:                             # what came before the agent told it was said here
                for channel, lines in list(self.buffers.items()):
                    for line in list(lines) if channel != NOTICE else ():
                        line.setdefault("server", server)
            self.server = server
        players: list[Any] = got.get("players") or []
        rows: list[tuple[int, str]] = [(r[0], r[1]) for r in players
                                       if jsonio.is_array(r) and len(r) == 2 and r[0] and r[1]]
        for pid, name in rows:
            before = self.ids.get(name.lower())
            if before is not None and before != pid and self.known.get(before) == name:
                del self.known[before]        # that player has another name now
            self.known[pid] = name
            self.ids[name.lower()] = pid
        playernames.load()                    # here, not when the window asks for a name
        if rows:
            playernames.note(server, rows)
        playernames.save_if_due()
        if rows and self.on_names:
            talked = {line.get("peer_id") for line in list(self.buffers[PRIVATE])} | set(self.begun)
            if any(pid in talked for pid, _name in rows):
                self.on_names(self)

    def begin(self, pid: int, who: str) -> None:
        """A conversation begun here with what the player typed: a name, or an id."""
        self.begun[pid] = who

    def who(self, pid: int, said: str = "", server: str = "") -> tuple[str, bool]:
        """(what to call the player with this id, whether that comes only from an earlier session).
        said: the name their messages came with. server: where the conversation was ("": here)."""
        here = not server or server == self.server
        typed = self.begun.get(pid, "") if here else ""
        for name in (self.known.get(pid, "") if here else "", said, typed):
            if name and not name.isdigit():
                return name, False
        kept = playernames.name_of(server or self.server, pid)
        return (kept, True) if kept else (said or typed or (str(pid) if pid else "?"), False)

    def elsewhere(self, server: str) -> bool:
        """A conversation of another server than the one this game is on now: its id is someone else's here."""
        return bool(server and self.server and server != self.server)

    @staticmethod
    def key(pid: int, name: str = "", server: str = "") -> str:
        """One conversation per player and server: by the game's id when known, else by name."""
        return ("id:%d" % pid if pid else "name:" + (name or "?").lower()) + ("@" + server if server else "")

    @staticmethod
    def peer_key(line: Line) -> str:
        return Feed.key(line.get("peer_id") or 0, line.get("peer") or "", line.get("server") or "")

    def conversations(self) -> list[dict[str, Any]]:
        """[{"key", "name", "id", "server", "last", "lines", "kept"}] of every private conversation, the latest
        first. kept: the name is an earlier session's (who)."""
        convs: dict[str, dict[str, Any]] = {}
        for n, line in enumerate(list(self.buffers[PRIVATE])):      # (a copy: the feed may add one meanwhile)
            k = self.peer_key(line)
            c = convs.setdefault(k, {"key": k, "name": line.get("peer") or "?", "id": line.get("peer_id") or 0,
                                     "last": 0.0, "lines": []})
            if line.get("peer") and not line["peer"].isdigit():
                c["name"] = line["peer"]        # a name beats an id shown as a number
            c["server"] = line.get("server", "")
            c["last"] = line["when"]
            c["order"] = n                   # arrival order: two messages can come in the same second
            c["lines"].append(line)
        for c in convs.values():
            c["name"], c["kept"] = self.who(c["id"], c["name"], c["server"])
        return sorted(convs.values(), key=lambda c: -c["order"])

    def _ask(self, line: str) -> str:
        with self.send_lock:
            if self.sender is not None and time.monotonic() - self.sender_used > SENDER_IDLE:
                self.sender.close()          # the agent has dropped it, or is about to
                self.sender = None
            if self.sender is None:
                self.sender = AgentLink(pid=self.pid)
                self.sender.send("arm")
            reply = self.sender.send(line)
            self.sender_used = time.monotonic()
            return reply

    def id_of(self, who: str, named: bool = False) -> int | None:
        """The game's id for a player: typed as a number, or a name the game has shown since it was
        opened (agent v34 `idof`). None when it isn't known - never an earlier session's name
        (playernames): someone else may have it by now. named: who is a name the game showed (a chat
        line's sender), so never an id, even when it is all digits."""
        who = who.strip()
        if not named and who.isascii() and who.isdigit():
            return int(who)
        # the same letters first: another player's name may differ only in case
        hit = next((pid for pid, name in list(self.known.items()) if name == who), None) or self.ids.get(who.lower())
        if hit:
            return hit
        try:
            n = int(self._ask("idof " + who))
        except (AgentError, OSError, ValueError):
            self.sender = None
            return None
        return n or None

    # ---------------------------------------------------------------- voice messages
    def voice_ready(self) -> str | None:
        """None when this game's agent does voice messages, else why not, for the player."""
        if self.unsupported or self.version < AGENT_VOICE:
            return _("Voice messages need the new agent in this game: restart the game.")
        return None

    def play_voice(self, name: str) -> str | None:
        """Plays a voice message (the agent decodes it with the game's own codec). None, or why not."""
        why = self.voice_ready()
        if why:
            return why
        try:
            r = self._ask("voice play " + name)
        except (AgentError, OSError) as e:
            self.sender = None
            return _("The game didn't play it: {why}", why=e)
        if not r.startswith("wav "):
            return _("The game didn't play it: {why}", why=r)
        path = r[4:].rsplit(" ", 1)[0]
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return None

    def record_voice(self) -> str | None:
        """Starts recording from the game's microphone. None, or why not."""
        why = self.voice_ready()
        if why:
            return why
        try:
            r = self._ask("voice record")
        except (AgentError, OSError) as e:
            self.sender = None
            return _("The game didn't start recording: {why}", why=e)
        return None if r == "recording" else _("The game didn't start recording: {why}", why=r)

    def send_voice(self, channel: str | None = None, to: int = 0) -> str | None:
        """Stops recording and sends it: to Team or Gang (channel "4" or "3"), or to the player with
        id to. None when sent, else why not; voice_parts then says in how many messages (the agent
        cuts a recording longer than 20 s into parts of about the same length, as the game takes
        no longer one)."""
        self.voice_parts = 0
        line = "voice send pm %d" % to if to else "voice send %s" % channel
        try:
            r = self._ask(line)
        except (AgentError, OSError) as e:
            self.sender = None
            return _("The game didn't send it: {why}", why=e)
        if r.startswith("sent"):
            bits = r.split()
            self.voice_parts = int(bits[1]) if len(bits) > 1 and bits[1].isascii() and bits[1].isdigit() else 1
            return None
        if "too short" in r:
            return _("That was too short to send - hold on a little longer.")
        if "nothing was recorded" in r:
            return _("Nothing was recorded: check the microphone the game uses.")
        return _("The game didn't send it: {why}", why=r)

    def cancel_voice(self) -> None:
        try:
            self._ask("voice cancel")
        except (AgentError, OSError):
            self.sender = None

    def say_to(self, key: str, text: str) -> str | None:
        """A line to a channel ("0".."6") or to one room ("5@10"). None when sent, else why not."""
        if is_room(key):
            channel, room = room_of(key)
            return self.say(int(channel), text, room=room)
        return self.say(int(key), text)

    def say(self, channel: int, text: str, room: int = 0) -> str | None:
        """A line on a chat channel (0-6), or into one of its rooms (5 and 6). Returns None when
        sent, else why not, for the player."""
        text = " ".join(text.split())
        if not text:
            return _("Type a message first.")
        try:
            r = self._ask("sayin %d %d %s" % (channel, room, text) if room else "say %d %s" % (channel, text))
        except (AgentError, OSError) as e:
            self.sender = None
            return _("The game didn't take it: {why}", why=e)
        if r == "sent":
            return None
        if "not in that room" in r:
            return _("You aren't in {room} any more: join it again in the game.",
                     room=self.room_label(room_key(str(channel), room)))
        if "international" in r:
            return _("Join an international room in the game first.")
        if "private channel" in r:
            return _("Join a private channel in the game first.")
        return _("The game didn't take it: {why}", why=r)
