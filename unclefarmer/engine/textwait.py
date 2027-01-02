"""`wait_text` in a script: the next line the game speaks, announces or shows in the chat that holds a
text. Private messages are never read: they are not among these lines (the Messenger has them).

A wait_text after a command that did something in the game (ANSWERED) also counts the lines from
that command's start, as the game's answer has often come before the script reaches wait_text."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from typing import Any

from .. import chat, jsonio
from ..clock import clock_for
from ..link import AgentError
from .bot import Bot

SOURCES = ("game", "chat", "all")     # from=: the game's own lines, the players' chat lines, or both
LOOK = 0.1                            # seconds between two looks: the agent keeps only 40 spoken lines
Heard = tuple[str, str]               # (the line, where: "said", "notice" or a chat room's name)
# Where the two streams stand: (the spoken lines' stamp, None when not looked at; the chat lines' number)
Mark = tuple[int | None, int]

# The commands the game may answer with a line ...
ANSWERED = frozenset({"talk", "choose", "use", "key", "hold", "chat"})
# ... and those that may stand between one and its wait_text without losing the answer
BETWEEN = frozenset({"set", "say", "wait", "wait_until", "wait_text", "read_menu", "read_item", "stop_when",
                     "if", "repeat", "while", "call", "break", "heal",
                     "sound_watch", "sound_mute", "sound_wait"})


class Unreadable(Exception):
    """This game's agent can't give the game's lines (an older one)."""


def _read(b: Bot, request: str) -> dict[str, Any]:
    try:
        got = b.a.json(request)
    except AgentError as e:
        if str(e) != "bad reply":       # a lost link is the run's to handle
            raise
        raise Unreadable() from None
    if not jsonio.is_object(got) or "error" in got:
        raise Unreadable()
    return got


def _rows(got: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = got.get(key)
    return [row for row in rows if jsonio.is_object(row)] if jsonio.is_array(rows) else []


def _now_said(b: Bot) -> int:
    return int(_read(b, "said 0").get("now", 0) or 0)


def _last_chat(b: Bot) -> int:
    return int(_read(b, "chat 0").get("last", 0) or 0)


def mark(b: Bot) -> Mark | None:
    """Where the game's lines stand now, for a wait_text that counts what follows; None when this
    game can't say (wait_text says so itself)."""
    try:
        return _now_said(b), _last_chat(b)
    except Unreadable:
        return None


class Listener:
    """The lines that arrive from the moment it is made, or from since. where: one of SOURCES;
    rooms: a chat channel's number -> its name in a script; me and sent: our character and the chat
    lines the script itself wrote, never heard back."""

    def __init__(self, b: Bot, where: str, rooms: Mapping[int, str], me: str, sent: Collection[str],
                 since: Mark | None = None) -> None:
        self.b, self.where, self.rooms = b, where, rooms
        self.me, self.sent = me.casefold(), sent
        self.said = since[0] if since else None
        if self.said is None and where != "chat":
            self.said = _now_said(b)
        self.chat = since[1] if since else _last_chat(b)

    def mark(self) -> Mark:
        return self.said, self.chat

    def new(self) -> list[tuple[int, str, str]]:
        """(its place in its stream, the line, where) of each line not seen yet."""
        return self._spoken() + self._written()

    def _spoken(self) -> list[tuple[int, str, str]]:
        if self.where == "chat":
            return []
        out: list[tuple[int, str, str]] = []
        for row in _rows(_read(self.b, "said %d" % (self.said or 0)), "said"):
            stamp = int(row.get("t", 0) or 0)
            self.said = max(self.said or 0, stamp)
            out.append((stamp, str(row.get("text") or "").strip(), "said"))
        return [(stamp, line, where) for stamp, line, where in out if line]

    def _written(self) -> list[tuple[int, str, str]]:
        got = _read(self.b, "chat %d" % self.chat)
        self.chat = int(got.get("last", self.chat) or self.chat)
        out: list[tuple[int, str, str]] = []
        for row in _rows(got, "chat"):
            number = int(row.get("n", self.chat) or self.chat)
            line = str(row.get("text") or "").strip()
            name = str(row.get("name") or "")
            channel = chat.channel_of(int(row.get("channel", -1)))
            if not line:                    # a voice message
                continue
            if channel == chat.NOTICE and not name:     # the game's own: no player writes on these numbers
                if self.where != "chat":
                    out.append((number, line, "notice"))
            elif self.where != "game" and not self._ours(name, line):
                out.append((number, line, "notice" if channel == chat.NOTICE else self.rooms[int(channel)]))
        return out

    def _ours(self, name: str, line: str) -> bool:
        return name.casefold() == self.me if name else line in self.sent


def wait(listener: Listener, pattern: str, seconds: float) -> Heard | None:
    """The first new line holding pattern (letter case aside), or None after seconds. The listener's
    mark is then just past it, for the next wait_text. Stop and Pause work all along."""
    b = listener.b
    end = clock_for(b).time() + seconds
    while True:
        b.check()
        chat_before = listener.chat
        for place, line, where in listener.new():
            if re.search(pattern, line, re.I):
                if where == "said":     # (this look's chat lines weren't read through yet)
                    listener.said, listener.chat = place, chat_before
                else:
                    listener.chat = place
                return line, where
        left = end - clock_for(b).time()
        if left <= 0:
            return None
        b.sleep(min(LOOK, left))
